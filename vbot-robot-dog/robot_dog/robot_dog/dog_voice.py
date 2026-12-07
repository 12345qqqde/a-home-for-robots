# -*- coding: utf-8 -*-
"""dog_voice.py —— 机器狗对话层（跑在狗上，通过 aorta CLI 执行）。

能力：
  - 文本对话：中文口令 → 动作 → 狗执行 → TTS 回应
  - 动作：站起 / 前进 / 后退 / 左移 / 右移 / 左转 / 右转 / 停止 / 说话 / 状态
  - 安全：动之前查姿态（趴着先要求站起）；雷达有数据时查前方净空
  - HTTP：GET / 聊天页  POST /api/chat  GET /api/state  GET /api/health

部署：scp 到狗 /tmp/dog_voice.py；`source /tmp/dog_env.sh && nohup python3 /tmp/dog_voice.py > /tmp/dog_voice.log 2>&1 &`
隧道：ssh -N -L 8767:127.0.0.1:8767 dog   →  浏览器开 http://127.0.0.1:8767/
"""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AORTA = "/opt/vita/aorta/bin/aorta"
COLLECTOR = "http://127.0.0.1:8766"
MAX_MOVE = 1.2
MAX_TURN = 0.8

LOG = []
LOG_LOCK = threading.Lock()


def log(role, text, extra=None):
    with LOG_LOCK:
        LOG.append({"t": time.strftime("%H:%M:%S"), "role": role, "text": text,
                    "extra": extra or {}})
        del LOG[:-200]


def run(args, timeout=20):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        return (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        # echo 类长流命令到点被杀：保留已捕获的部分输出（否则摸头/人检测全丢）
        out = (e.stdout or b"") + (e.stderr or b"")
        return out.decode("utf-8", "replace") if out else f"__ERR__ {e}"
    except Exception as e:
        return f"__ERR__ {e}"


def svc(name, payload, timeout=20):
    out = run([AORTA, "service", "call", name, json.dumps(payload, ensure_ascii=False)], timeout)
    st = re.search(r"status:\s*\"?([A-Z_]+)", out)
    msg = re.search(r'message:\s*"([^"]*)"', out)
    return {"ok": bool(st and st.group(1) in ("OK", "SUCCESS", "SUCCEEDED", "TRUE")),
            "status": st.group(1) if st else None,
            "message": msg.group(1) if msg else out[-200:].strip()}


_WAKE_TS = [0.0]


def tts_wake():
    """解除低功耗语音抑制/动作模式并开闲聊，否则 set_speak 受理但 TTS 不出声。
    每 25s 最多唤醒一次（狗进低功耗会重新抑制）。"""
    now = time.time()
    if now - _WAKE_TS[0] < 25:
        return
    _WAKE_TS[0] = now
    svc("/speech_control", {"request_type": 14, "enable": False, "mode": 0}, 6)
    svc("/speech_control", {"request_type": 8, "enable": False, "mode": 0}, 6)
    svc("/speech_control", {"request_type": 4, "enable": True, "mode": 0}, 6)


def speak(text):
    """官方 SetSpeak：target_state=1(开始播报) + mode=1(人声) + human_language_text。
    先解除语音抑制，确保 TTS 真出声（而非仅受理）。"""
    if not text:
        return {"ok": True}
    tts_wake()
    return svc("/speech/set_speak", {"target_state": 1, "mode": 1,
                                     "human_language_text": text[:180]})


def person(timeout=14):
    """狗自带 yolo 的 person 检测（/perception/detections2d）。不是人脸，是人。"""
    out = run([AORTA, "topic", "echo", "/perception/detections2d"], timeout)
    best = None
    # 逐条消息找 class_id: "person"，取最近一条里 score 最高的
    for blk in out.split("aorta_header"):
        if 'class_id: "person"' not in blk:
            continue
        for m in re.finditer(
                r"center_x:\s*([\d.]+),\s*center_y:\s*([\d.]+),\s*"
                r"width:\s*([\d.]+),\s*height:\s*([\d.]+)\s*\},\s*"
                r'class_id:\s*"person",\s*score:\s*([\d.]+)', blk):
            cx, cy, w, h, sc = (float(x) for x in m.groups())
            if best is None or sc > best["score"]:
                best = {"cx": cx, "cy": cy, "w": w, "h": h, "score": sc}
    fw = re.search(r"frame_width:\s*(\d+)", out)
    fh = re.search(r"frame_height:\s*(\d+)", out)
    W = float(fw.group(1)) if fw else 480.0
    H = float(fh.group(1)) if fh else 270.0
    if best:
        best["nx"] = round(best["cx"] / W, 3)
        best["ny"] = round(best["cy"] / H, 3)
        best["nw"] = round(best["w"] / W, 3)
        best["nh"] = round(best["h"] / H, 3)
    return {"person": best, "frame": [W, H], "raw_len": len(out),
            "raw": out[:200] if best is None else ""}


def head_servo(timeout=8):
    """读头伺服跟踪误差（摸头代理信号）：/lowlevel/servo_status 里
    head_pitch/head_yaw 的 target 与 current 之差。被摸/按时 current 偏离 target。"""
    out = run([AORTA, "topic", "echo", "--count", "1", "/lowlevel/servo_status"], timeout)
    res = {"pitch_err": 0.0, "yaw_err": 0.0, "pitch_target": 0.0, "yaw_target": 0.0}
    # 每个关节块：joint_name: "head_pitch" ... joint_target_angle: X ... joint_current_angle: Y
    for blk in out.split("joint_name:"):
        for jn, key in (("head_pitch", "pitch"), ("head_yaw", "yaw")):
            if blk.strip().startswith('"%s"' % jn) or blk.strip().startswith(jn):
                mt = re.search(r"joint_target_angle:\s*([-\d.]+)", blk)
                mc = re.search(r"joint_current_angle:\s*([-\d.]+)", blk)
                if mt and mc:
                    t, c = float(mt.group(1)), float(mc.group(1))
                    res[key + "_target"] = round(t, 4)
                    res[key + "_err"] = round(abs(c - t), 4)
    res["raw_len"] = len(out)
    return res


def collector(path, timeout=4):
    try:
        with urllib.request.urlopen(COLLECTOR + path, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:
        return {"_err": str(e)}


def posture():
    st = collector("/api/state")
    loco = (st.get("locomotion") or st.get("loco") or {})
    return str(loco.get("posture") or ""), st


def act(action, value):
    """执行一个动作，返回 (ok, 说明)。"""
    if action == "stand":
        # 实测可用序列（2026-12-06）：control_enable + set_run_mode 必须带
        # target_state=1，否则只设模式不站起。power_saving 字段是 type+enable，
        # 空 {} 会报 unknown field，且非必需，故去掉。service call 用位置参数。
        steps = []
        for name, payload in (
                ("/locomotion/control_enable", {"enable": True}),
                ("/locomotion/set_run_mode",
                 {"mode": 0, "target_state": 1,
                  "req_id": f"stand_{int(time.time()*1000)}", "pre_check": False})):
            r = svc(name, payload)
            steps.append(f"{name.split('/')[-1]}={r['status'] or r['message'][:20]}")
            time.sleep(0.8)
        return True, "站起：" + "，".join(steps)

    if action == "stop":
        goal = {"source": "robot_dog", "input_type": "DagSpec",
                "input": {"task_id": f"stop_{int(time.time()*1000)}",
                          "required_resources": [], "nodes": []}}
        p = "/tmp/_voice_stop.json"
        open(p, "w").write(json.dumps(goal))
        out = run([AORTA, "action", "send", "--non-blocking", "--json", "@" + p,
                   "/rcp/execute_task"], 15)
        return ("Status: SUCCEEDED" in out or "ACCEPTED" in out), out[-160:]

    if action == "lie":
        r = svc("/locomotion/lowlevel_action", {"mode": 4})  # SAFE_LAYDOWN_SEQUENCE
        ok = bool(r.get("ok")) or "SUCCESS" in str(r.get("status"))
        detail = f"lowlevel_action(mode=4)={r.get('status') or r.get('message', '')[:40]}"
        if not ok:
            # 兜底：旧两步流程
            r2 = svc("/locomotion/control_disable", {})
            r3 = svc("/system/power_saving/enable", {})
            detail += f"; 兜底 control_disable={r2.get('status')}, power_saving={r3.get('status')}"
        return True, "趴下：" + detail

    if action == "down":
        # 官方协调躺下预设（LEGS+HEAD），比 lowlevel mode4 更自然。
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": "action_down_from_phone.json"}}
        ok, detail = False, ""
        for attempt in range(4):
            ok, detail = _exec_preset(goal, "躺下(action_down_from_phone.json)", wait_s=22)
            if ok or not ("is_robot_static" in detail or "PRECONDITION" in detail
                          or "obstacle" in detail):
                break
            time.sleep(1.8)
        return ok, detail

    if action == "roll":
        # 官方无真打滚预设；用最接近的地面撒欢动作代替（扭屁股/伸懒腰/放松摇摆）。
        rel = str(value or "actions/TWIST_BUTT.json").strip()
        if not rel.endswith(".json"):
            rel = "actions/TWIST_BUTT.json"
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": rel}}
        ok, detail = False, ""
        for attempt in range(4):
            ok, detail = _exec_preset(goal, f"撒欢({rel})", wait_s=25)
            if ok or not ("is_robot_static" in detail or "PRECONDITION" in detail
                          or "obstacle" in detail):
                break
            time.sleep(1.8)
        return ok, detail

    if action in ("forward", "back", "left", "right"):
        base = {"forward": "base_action.MOVE_FORWARD", "back": "base_action.MOVE_BACKWARD",
                "left": "base_action.MOVE_LEFT", "right": "base_action.MOVE_RIGHT"}[action]
        d = max(0.1, min(MAX_MOVE, float(value or 0.5)))
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": "atom/move_param.json",
                          "template_args": [
                              {"name": "task_id", "value_json": json.dumps(f"mv_{int(time.time()*1000)}")},
                              {"name": "base_action_task", "value_json": json.dumps(base)},
                              {"name": "distance_m", "value_json": json.dumps(round(d, 2))},
                              {"name": "tts", "value_json": json.dumps("confirm")}]}}
        return _exec_preset(goal, f"{action} {d:.2f}m")

    if action in ("turn_left", "turn_right"):
        a = float(value or 0.52)
        if action == "turn_right":
            a = -a
        a = max(-MAX_TURN, min(MAX_TURN, a))
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": "atom/rotate_param.json",
                          "template_args": [
                              {"name": "task_id", "value_json": json.dumps(f"rt_{int(time.time()*1000)}")},
                              {"name": "angle_rad", "value_json": json.dumps(round(a, 3))},
                              {"name": "tts", "value_json": json.dumps("confirm")}]}}
        return _exec_preset(goal, f"{action} {a:.2f}rad")

    if action == "head":
        # 真·抬头/低头：/locomotion/head_action ANGLE_CONTROL，target_angles=[pitch,yaw] 弧度
        try:
            pitch, yaw = (value if isinstance(value, (list, tuple)) else (value, 0.0))
        except Exception:
            pitch, yaw = 0.5, 0.0
        r = svc("/locomotion/head_action",
                {"target_state": 1, "mode": 0, "req_id": f"head_{int(time.time()*1000)}",
                 "pre_check": False, "action_path": "", "duration_ms": 2500,
                 "loop_enabled": False, "playback_rate": 1.0,
                 "target_angles": [round(float(pitch), 3), round(float(yaw), 3)]})
        return bool(r.get("ok")), f"头部 pitch={pitch:+.2f}rad：{r.get('status') or r.get('message','')[:40]}"

    if action == "emo":
        mode = EMO_MAP.get(value or "", 48)
        r = svc("/display_node/play_emotion",
                {"target_state": 1, "req_id": f"emo_{int(time.time()*1000)}",
                 "pre_check": False, "mode": mode, "duration_ms": -1})
        ok = bool(r.get("ok")) or "SUCCESS" in str(r.get("status"))
        return ok, f"表情(mode={mode})：{r.get('status') or r.get('message', '')[:40]}"

    if action == "paw":
        # 官方现成抬爪握手预设（真肢体动作，RL_ACTION_POLICY1，非屏幕视频）。
        # 用户伸右手→狗抬左爪(SHAKEHAND_L)；伸左手→狗抬右爪(SHAKEHAND)。
        # 实测抬爪前置：狗必须 is_robot_static（站稳静止）+ 动作安全体积 0.2m 净空。
        # 刚坐下/刚停下时狗还在过渡→is_robot_static=false→PRECONDITION_FAILED，
        # 故对「未静止/障碍」这类瞬态前置失败自动重试几次（等狗站稳、人手稍离）。
        which = str(value or "left").lower()
        left = ("left" in which) or ("左" in which)
        preset = "actions/SHAKEHAND_L.json" if left else "actions/SHAKEHAND.json"
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": preset}}
        label = f"{'左' if left else '右'}爪握手({preset})"
        ok, detail = False, ""
        for attempt in range(6):
            ok, detail = _exec_preset(goal, label, wait_s=22)
            if ok:
                if attempt:
                    detail += f"（第{attempt + 1}次重试成功）"
                return True, detail
            transient = ("is_robot_static" in detail or "PRECONDITION" in detail
                         or "precondition" in detail or "safety_distance_obstacle" in detail
                         or "obstacle" in detail)
            if not transient:
                return False, detail
            time.sleep(2.0)
        return False, detail + "（重试6次仍前置失败：需狗站稳静止且周围0.2m净空）"

    if action == "highfive":
        # 官方击掌预设 HIGH_FIVE_L/R（真肢体动作）。与握手区分：
        # 握手=掌心侧/朝上要抓握→SHAKEHAND；击掌=掌心正对狗掌面竖起→HIGH_FIVE。
        which = str(value or "left").lower()
        left = ("left" in which) or ("左" in which)
        preset = "actions/HIGH_FIVE_L.json" if left else "actions/HIGH_FIVE_R.json"
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": preset}}
        label = f"{'左' if left else '右'}爪击掌({preset})"
        ok, detail = False, ""
        for attempt in range(6):
            ok, detail = _exec_preset(goal, label, wait_s=22)
            if ok:
                if attempt:
                    detail += f"（第{attempt + 1}次重试成功）"
                return True, detail
            transient = ("is_robot_static" in detail or "PRECONDITION" in detail
                         or "precondition" in detail or "safety_distance_obstacle" in detail
                         or "obstacle" in detail)
            if not transient:
                return False, detail
            time.sleep(2.0)
        return False, detail + "（重试6次仍前置失败：需狗站稳静止且周围0.2m净空）"

    if action == "sit":
        # 官方坐下预设 actions/SITUP.json（body+head+emotion+light+speak）。
        # 注意：不能用 action_sit_from_phone.json，它的 body 节点是 FIXED_LAYDOWN（趴下）。
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": "actions/SITUP.json"}}
        return _exec_preset(goal, "坐下(actions/SITUP.json)", wait_s=22)

    if action == "preset":
        # 通用预设执行口：value = 预设相对路径，如 actions/WAVE.json
        rel = str(value or "").strip()
        if not rel.endswith(".json"):
            return False, f"预设路径需以 .json 结尾：{rel}"
        goal = {"source": "robot_dog", "input_type": "DagPresetRef",
                "input": {"relative_path": rel}}
        return _exec_preset(goal, f"预设({rel})", wait_s=22)

    return False, f"未知动作 {action}"


def _exec_preset(goal, label, wait_s=8):
    p = "/tmp/_voice_goal.json"
    open(p, "w").write(json.dumps(goal))
    out = run([AORTA, "action", "send", "--non-blocking", "--json", "@" + p,
               "/rcp/execute_task"], 20)
    gid = re.search(r"--goal-id\s+([0-9a-fA-F-]+)", out)
    gsec = re.search(r"--goal-secret\s+([0-9a-fA-F]+)", out)
    if not (gid and gsec):
        return False, "发送失败：" + out[-160:]
    # 身体预设（SITUP/SHAKEHAND）是多节点序列，实测 >8s 才完成；等够时长，
    # 不要在 PENDING 时过早 cancel（会打断正在坐下的动作）。
    w = run([AORTA, "action", "wait", "--goal-id", gid.group(1), "--goal-secret",
             gsec.group(1), "--timeout", str(wait_s), "/rcp/execute_task"], wait_s + 8)
    m = re.search(r"Status:\s*(\S+)", w)
    status = m.group(1) if m else "PENDING"
    mm = re.search(r'message:\s*"([^"]{0,120})"', w)
    msg = mm.group(1) if mm else ""
    if status == "PENDING":
        run([AORTA, "action", "cancel", "--goal-id", gid.group(1), "--goal-secret",
             gsec.group(1), "/rcp/execute_task"], 8)
        return False, f"{label}：{wait_s} 秒内未完成（PENDING），已取消"
    return status == "SUCCEEDED", f"{label}：{status}" + (f"（{msg}）" if msg else "")


# ---------------- 中文口令解析 ----------------
NUM = {"半": 0.5, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5,
       "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

# play_emotion 的 mode 是**视频序号**（get_supported_emotions 实测：034_please / 048_say_hi /
# 051_high_five / 088_WAVE / 032_wolf_howl），不是 EmotionMethod 枚举。旧映射全错位，已改。
EMO_MAP = {
    "开心": 20, "happy": 20, "笑": 20, "笑一个": 20,
    "害羞": 22, "shy": 22,
    "打招呼": 48, "say_hi": 48, "你好": 48,
    "挥手": 88, "wave": 88,
    "高五": 51, "击掌": 51, "high_five": 51, "握手": 51,
    "作揖": 34, "拜托": 34, "please": 34,
    "听我说话": 21, "listen": 21, "说话": 26, "talk": 26,
    "难过": 4, "sad": 4, "生气": 12, "angry": 12,
    "惊讶": 14, "surprise": 14, "眨眼": 1, "blink": 1,
    "睡觉": 23, "sleeping": 23, "醒来": 27, "wakeup": 27,
    "wink": 28, "dizzy": 18, "fear": 11, "courage": 17,
}


def _dist(m):
    v = m.group(2) if m.lastindex and m.lastindex >= 2 else None
    if v and re.match(r"^[0-9.]+$", v):
        return float(v)
    return NUM.get(v, 0.5) if v else 0.5


def parse(text):
    t = text.strip().lower()
    t = re.sub(r"[，。！？、,.!?\s]", "", t)
    # 趴下
    if re.search(r"趴下|躺下|卧倒|sleep|睡觉", t):
        return "lie", None
    # 站起
    if re.search(r"站起|站起来|起身|站立|站好|起来|start|唤醒|醒醒", t):
        return "stand", None
    # 停
    if re.search(r"停下|停止|别动|不要动|别走|站住|定住|停|stop|hold", t):
        return "stop", None
    # 转向（先于平移判断）
    m = re.search(r"(左转|右转|转向左|转向右|朝左|朝右|向左|向右)\s*(\d+)?\s*(度|°|deg)?", t)
    if m:
        action = "turn_left" if ("左" in m.group(1)) else "turn_right"
        deg = float(m.group(2)) if m.group(2) else 30.0
        return action, min(0.8, deg * 3.14159 / 180.0)
    # 平移
    m = re.search(r"(前进|向前|往前|直走|向前走|走过来|过来|靠近|上前|走)\s*([0-9.]+|[半一两二三四五六七八九十])?\s*(米|m)?", t)
    if m:
        return "forward", min(MAX_MOVE, _dist(m))
    m = re.search(r"(后退|向后|往后|退后|往回|回去|退)\s*([0-9.]+|[半一两二三四五六七八九十])?\s*(米|m)?", t)
    if m:
        return "back", min(MAX_MOVE, _dist(m))
    m = re.search(r"(左移|向左平移|往左挪|往左走)\s*([0-9.]+|[半一两二三四五六七八九十])?", t)
    if m:
        return "left", min(MAX_MOVE, _dist(m))
    m = re.search(r"(右移|向右平移|往右挪|往右走)\s*([0-9.]+|[半一两二三四五六七八九十])?", t)
    if m:
        return "right", min(MAX_MOVE, _dist(m))
    # 表情（display_node/play_emotion）
    m = re.search(r"(?:做个?表情|表情|笑一个|害羞|打个招呼|打招呼|挥手|高五|击掌|开心|难过|生气|惊讶|眨眼|听我说话|wink|dizzy)", t)
    if m:
        return "emo", m.group(0)
    # 说话
    m = re.search(r"(?:说|喊|念|读)\s*[：:]?\s*(.{1,80})", t)
    if m:
        return "say", m.group(1)
    if re.search(r"状态|什么情况|报告|在哪|电量|电池|怎么样", t):
        return "status", None
    return "chat", None


def handle(text):
    action, value = parse(text)
    log("user", text)
    if action == "chat":
        reply = ("我只听得懂这些：站起、前进/后退/左移/右移 N 米、左转/右转 N 度、"
                 "停下、说话、状态、做个表情（开心/害羞/打招呼/高五/难过/惊讶）。"
                 "比如「前进半米」「左转30度」「开心一下」。")
        speak(reply[:80])
        log("dog", reply)
        return {"reply": reply, "action": "chat", "ok": True}

    if action == "say":
        r = speak(value)
        reply = (f"好的，我说：{value}" if r.get("ok")
                 else f"说话服务没成功：{r.get('message', '')[:80]}")
        log("dog", reply, {"speak": r})
        return {"reply": reply, "action": "say", "ok": bool(r.get("ok"))}

    if action == "status":
        name, st = posture()
        pose = st.get("pose") or {}
        bms = st.get("bms") or {}
        pts = len(st.get("lidar") or [])
        charging = "充电中" if bms.get("charging") else "未充电"
        reply = (f"姿态 {name or '未知'}（{charging}）；电量 {bms.get('soc', '-')}%；"
                 f"位姿 x={pose.get('x', '-')} y={pose.get('y', '-')} yaw={pose.get('yaw', '-')}；"
                 f"雷达 {pts} 点")
        speak("我正趴着充电" if "LYING" in name and bms.get("charging") else "我在报告状态")
        log("dog", reply)
        return {"reply": reply, "action": "status", "ok": True}

    if action == "emo":
        ok, detail = act("emo", value)
        reply = "好的，看我表情。" if ok else "表情没播出来"
        log("dog", reply, {"action": "emo", "value": value, "detail": detail})
        return {"reply": reply, "action": "emo", "ok": ok, "detail": detail}

    if action in ("forward", "back", "left", "right", "turn_left", "turn_right"):
        name, _ = posture()
        if "LYING" in name or name in ("", "Unknown") or "POWER_SAVING" in name:
            reply = f"我现在是趴着的（{name or '未知'}），先说「站起」，我才能动。"
            speak("我先趴着，请让我站起来")
            log("dog", reply)
            return {"reply": reply, "action": "blocked_posture", "ok": False}

    spoken = {"forward": "好的，往前走", "back": "好的，往后退",
              "left": "好的，向左移", "right": "好的，向右移",
              "turn_left": "好的，向左转", "turn_right": "好的，向右转",
              "lie": "好的，我趴下", "stand": "好的，我站起来",
              "stop": "好的，我停下"}.get(action, "好的")
    speak(spoken)  # 先出声确认，再执行，降低体感延时
    ok, detail = act(action, value)
    if not ok:
        speak("没执行成功")
    reply = ("好的，执行完成。" if ok else "没执行成功。") + ("" if ok else f"（{detail}）")
    log("dog", reply, {"action": action, "value": value, "detail": detail})
    return {"reply": reply, "action": action, "value": value, "ok": ok, "detail": detail}


PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>机器狗对话</title>
<style>
body{margin:0;background:#0b1020;color:#dfe8ff;font:15px/1.6 system-ui,"Microsoft YaHei"}
.wrap{max-width:760px;margin:0 auto;padding:14px}
h1{font-size:16px;margin:6px 0 12px;color:#8fb4ff;font-weight:600}
#chat{background:#111a33;border:1px solid #23345c;border-radius:12px;height:52vh;overflow:auto;padding:12px}
.msg{display:flex;margin:6px 0}
.msg .b{max-width:78%;padding:8px 12px;border-radius:12px;white-space:pre-wrap}
.me .b{background:#2b5cff;color:#fff;margin-left:auto}
.dog .b{background:#1b2745;border:1px solid #2c3f6b}
.meta{font-size:11px;color:#6b7ea8;margin-top:3px}
.bar{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
button{background:#1b2745;color:#cfe0ff;border:1px solid #2c3f6b;border-radius:9px;padding:7px 12px;cursor:pointer}
button:hover{background:#24365f}
input{flex:1;background:#0f1830;color:#dfe8ff;border:1px solid #2c3f6b;border-radius:9px;padding:10px}
.busy{opacity:.5}
</style>
<div class="wrap">
<h1>机器狗对话 · 文本口令</h1>
<div id="chat"></div>
<div class="bar">
  <input id="q" placeholder="试试：站起 / 前进半米 / 左转30度 / 状态 / 停下" autofocus>
  <button id="mic" title="语音输入">🎤 说话</button>
  <button id="send">发送</button>
  <button id="stop">急停</button>
</div>
<div class="bar">
  <button data-c="站起">站起</button><button data-c="前进半米">前进0.5m</button>
  <button data-c="后退半米">后退0.5m</button><button data-c="左转30度">左转30°</button>
  <button data-c="右转30度">右转30°</button><button data-c="状态">状态</button>
</div>
<div class="meta" id="hint">动作是离散的：一次 ≤1.2m / ≤0.8rad；趴着时先「站起」；充电中可能拒绝站起。</div>
</div>
<script>
const chat=document.getElementById('chat'),q=document.getElementById('q');
function add(who,txt){
  const d=document.createElement('div');d.className='msg '+who;
  d.innerHTML='<div class="b">'+txt.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\\n/g,'<br>')+'</div>';
  chat.appendChild(d);chat.scrollTop=chat.scrollHeight;
}
async function send(text){
  if(!text.trim())return;add('me',text);
  q.value='';q.classList.add('busy');
  try{
    const r=await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
    const j=await r.json();
    add('dog',(j.reply||'')+(j.ok?'':' ▸ 未执行'));
  }catch(e){add('dog','连不上狗：'+e);}
  q.classList.remove('busy');q.focus();
}
document.getElementById('send').onclick=()=>send(q.value);
q.addEventListener('keydown',e=>{if(e.key==='Enter')send(q.value);});
document.getElementById('stop').onclick=()=>send('停下');
document.querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>send(b.dataset.c));
// 语音输入（Chrome/Edge，中文）
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
const mic=document.getElementById('mic');
if(SR){
  const rec=new SR();rec.lang='zh-CN';rec.interimResults=false;rec.maxAlternatives=1;
  let on=false;
  mic.onclick=()=>{ if(on){rec.stop();return;} mic.textContent='🎙 听着…'; rec.start(); };
  rec.onstart=()=>{on=true;};
  rec.onend=()=>{on=false;mic.textContent='🎤 说话';};
  rec.onerror=(e)=>{add('dog','听不清（'+e.error+'），再说一次或直接打字');};
  rec.onresult=(e)=>{const t=e.results[0][0].transcript;send(t);};
}else{mic.onclick=()=>add('dog','这个浏览器不支持语音识别，请用 Chrome/Edge，或直接打字');}
add('dog','我在。可以打字，也可以点 🎤 说话。口令：站起 / 前进半米 / 左转30度 / 停下 / 状态。');
</script></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path.startswith("/api/health"):
            self._send(200, json.dumps({"ok": True, "t": time.time()}).encode())
        elif self.path.startswith("/api/state"):
            st = collector("/api/state")
            self._send(200, json.dumps(st, ensure_ascii=False, default=str).encode())
        elif self.path.startswith("/api/person"):
            try:
                self._send(200, json.dumps(person(), ensure_ascii=False).encode())
            except Exception as e:
                self._send(200, json.dumps({"person": None, "err": str(e)}).encode())
        elif self.path.startswith("/api/headservo"):
            try:
                self._send(200, json.dumps(head_servo(), ensure_ascii=False).encode())
            except Exception as e:
                self._send(200, json.dumps({"err": str(e)}).encode())
        elif self.path.startswith("/api/log"):
            with LOG_LOCK:
                self._send(200, json.dumps(LOG[-40:], ensure_ascii=False).encode())
        else:
            self._send(404, b"{}")

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode() or "{}")
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}).encode())
            return
        if self.path.startswith("/api/head"):
            # 真·头部舵机：{"pitch":0.6,"yaw":0,"ms":2500}
            try:
                ok, detail = act("head", [float(body.get("pitch", 0.5)),
                                          float(body.get("yaw", 0.0))])
            except Exception as e:
                ok, detail = False, str(e)
            self._send(200, json.dumps({"ok": ok, "detail": detail}, ensure_ascii=False).encode())
        elif self.path.startswith("/api/act"):
            # 统一执行口：{"action":"emo|head|stand|stop|say|move","value":...}
            try:
                ok, detail = act(str(body.get("action", "")), body.get("value"))
            except Exception as e:
                ok, detail = False, str(e)
            self._send(200, json.dumps({"ok": ok, "detail": detail}, ensure_ascii=False).encode())
        elif self.path.startswith("/api/chat"):
            text = str(body.get("text", "")).strip()
            if not text:
                self._send(400, json.dumps({"error": "empty"}).encode())
                return
            try:
                res = handle(text)
            except Exception as e:
                res = {"reply": f"出错了：{e}", "ok": False, "action": "error"}
            self._send(200, json.dumps(res, ensure_ascii=False).encode())
        else:
            self._send(404, b"{}")


def main():
    srv = ThreadingHTTPServer(("0.0.0.0", 8767), H)
    print("[dog_voice] http://0.0.0.0:8767/  对话层", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
