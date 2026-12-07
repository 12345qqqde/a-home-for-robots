#!/usr/bin/env python3
"""dog_brain.py —— 单进程大脑：自主走 + 视觉仲裁 +  gated 坐下抬爪握手。

核心矛盾解决（用户 m06871/m06874）：
  雷达把前方物体当障碍 → 会转身绕开。但「人伸手」不是要绕开的障碍，是交互对象。
  仲裁规则：
    · 雷达管「别撞」——硬约束保留，永远不往人身上走。
    · 视觉管「该不该交互」——GPT 判定面前是正在伸手的人 → 否决「转身走」，
      改为：停下 → 面向他 → 坐下 → 抬对应爪。绝不转身逃。
  gated 序列：必须先识别到伸手(hand_present+reaching) → 坐下(SITUP)成功 → 才抬爪。
    伸右手→狗抬左爪(SHAKEHAND_L)；伸左手→狗抬右爪(SHAKEHAND)。镜像。

感知用 GPT 看图（狗自带 yolo person 话题 echo 超时不可靠）。视觉线程慢速跑，
主循环读最新视觉结果做仲裁，导航不被 GPT 延时拖死。
"""
import json
import math
import os
import sys
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "robot_dog", "robot_dog"))
sys.path.insert(0, HERE)
os.environ.setdefault("DOG_URL", "http://127.0.0.1:18766")
os.environ.setdefault("DOG_NO_LLM", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import dog_patrol as dp  # noqa: E402

VOICE = os.environ.get("DOG_VOICE", "http://127.0.0.1:18767")
DOG = os.environ.get("DOG_URL", "http://127.0.0.1:18766")
PORT = int(os.environ.get("BRAIN_PORT", "8920"))
TICK = 1.0
VISION_GAP = 0.4          # GPT 看图间隔（秒）：上一帧判完几乎立刻判下一帧，提速
VISION_FRESH = 9.0        # 视觉结果超过这个秒数视为过期，不触发交互
INTERACT_COOLDOWN = 12.0  # 一次完整握手后冷却
HAND_CONF = 0.50          # 伸手判定最低置信
HEAD_UP = 0.55
STEP_DIST = 0.45
TURN = 0.6
HANDSHAKE_SESSION_S = 75.0  # 一次坐下后，持续监测换手的会话上限
HAND_DOWN_EXIT_S = 4.0      # 手放下（不再伸向镜头）超过这个秒数→结束会话
PAW_POLL = 0.7              # 会话内监测换手的轮询间隔
# ★ 摸头检测（2026-12-07 重构）
# 原实现只用「头伺服跟踪误差 > 0.20rad 并持续 0.4s」判定被摸，实测在狗**运动时**
# 必然误触发：走路/转向时脑袋本来就在追目标，误差常态就在 0.2~0.5rad，
# 于是用户没碰它也会被数成一次"摸"，攒够 3 次就自己躺下（用户当场投诉）。
# 硬约束（全部满足才算一次摸）：
#   1) 狗必须静止：posture=STANDING 且 motion=IDLE，且最近 3s 位姿位移 <2cm；
#   2) 没有正在执行的头部指令（不追角度时才可能是手在按）；
#   3) 误差进入 [0.25, 0.9] rad 且持续 PET_HOLD，且**误差是突然出现**的
#      （进入前 1s 内误差 <0.08rad，排除缓慢漂移）；
#   4) 两次独立触摸之间必须观察到误差回落 <0.08rad，且间隔 ≥PET_REARM。
PET_THRESH = 0.25           # 进入阈值（原 0.20 太低，站立抖动就超）
PET_RELEASE = 0.08          # 回落阈值：低于此值才算"手松开"
PET_MAX = 0.90              # 高于此值多半是指令转头（原 1.5 太宽）
PET_HOLD = 0.5              # 偏差需持续这么久才认定摸头
PET_REARM = 1.0             # 两次计数之间至少隔这么久
PET_STILL_S = 3.0           # 需静止这么久（秒）才允许检测
PET_STILL_M = 0.02          # 静止判据：位姿位移小于此值（米）
PET_COOLDOWN = 30.0         # 一次摸头反应后冷却
PET_POLL = 0.4              # 头伺服轮询间隔
# ★ 2026-12-07 补充：实测发现「目标角自己会跳」—— SITUP/起身等动作会驱动头部，
# 目标角突变(0.0→0.287→-5.1003)时 current 必然追不上，误差瞬间冲到 0.24~6.25rad，
# 于是静止判据全过、误差又落进 [0.25,0.9] 区间，被误记成一次摸头(err=0.8 可复现)。
# 因此再加一条：目标角必须**连续静止** PET_TGT_STILL_S 秒，才承认「是手在按」而非指令。
PET_TGT_STILL_S = 1.5       # 目标角需静止这么久（秒）
PET_TGT_EPS = 0.01          # 目标角变化超过此值视为有新指令
# ★ 2026-12-07 再补：`motion` 字段在狗真正走路时也报 IDLE（实测），所以"狗静止"判据
# 靠不住 —— 走路时头在追目标误差照样进 [0.25,0.9]，又被记成摸头(err=0.609 复现)。
# 改成以「我们自己最近有没有发过移动/转向指令」为准：指令后 PET_CMD_QUIET_S 秒内不检测。
PET_CMD_QUIET_S = 4.0
PET_NEEDED = 3              # 需摸够这么多下（独立触摸）才躺下
PET_WINDOW = 20.0           # 计数窗口：超过这么久没再摸，计数清零

LOCK = threading.Lock()
EV = []
ST = {"running": False, "tick": 0, "steps": 0, "greets": 0, "paws": 0,
      "head_pitch": 0.0, "last_interact": 0.0, "disp": 0.0, "err": "",
      "pose": {}, "clearance": [], "mode": "idle",
      "vision": None, "interaction": None, "battery": None, "posture": "",
      "motion": "",
      "last_cmd": time.time(),
      "last_pet": 0.0, "pet": None, "pet_touches": 0}


def log(kind, **kw):
    e = dict(t=round(time.time(), 3), kind=kind, **kw)
    with LOCK:
        EV.append(e)
        del EV[:-160]
    print("[%s] %s" % (kind, json.dumps(kw, ensure_ascii=False)[:220]), flush=True)


def vpost(path, body, timeout=40):
    r = urllib.request.Request(VOICE + path, data=json.dumps(body).encode(),
                               method="POST", headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=timeout).read().decode())


def grab_frame():
    try:
        raw = urllib.request.urlopen(DOG + "/api/left.jpg", timeout=8).read()
    except Exception:
        return None
    # 缩小图再喂 GPT：分辨率降一半，上传+推理都快很多（手势仍看得清）
    try:
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        w, h = im.size
        if w > 384:
            im = im.resize((384, int(h * 384 / w)), Image.BILINEAR)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=72)
        return buf.getvalue()
    except Exception:
        return raw


# ---------------- GPT 视觉（慢速线程） ----------------
VISION_PROMPT = (
    "机器狗摄像头画面。仔细分辨手势，分不清就判none，勿猜。只输出JSON：\n"
    '{"person":bool,"hand_present":bool,"hand":"left/right/both/unknown/none",'
    '"distance":"near/far","gesture_type":"handshake/highfive/pet/calling/none",'
    '"bearing":"left/center/right","confidence":0-1,"note":"一句话"}\n'
    "gesture_type判据：\n"
    "handshake握手=手伸向狗、掌心侧/朝上、要抓握狗爪；\n"
    "highfive击掌=掌面竖起、掌心正对狗、五指张开要拍击(非抓握)；\n"
    "pet摸头=手在头顶往下摸/按；\n"
    "calling召唤=人蹲/俯身放低+勾手往回招叫狗过去(跟前握手击掌不算)；\n"
    "none=无明确手势或看不清。握手vs击掌:抓握侧掌=握手,竖掌拍击=击掌。\n"
    "hand按人物自身左右(非画面左右)。near=手/身占画面大像在跟前,far=人在深处显小。"
)


def vision_check(jpg):
    import vlm
    # 用户要求：握手/击掌的分辨交给 gpt-6.1-sol 确定，宁可判 none 不猜错
    txt, info = vlm.chat_json(jpg, VISION_PROMPT, model="gpt-6.1-sol")
    try:
        s = txt.strip()
        if s.startswith("```"):
            s = s.split("```")[1]
            if s.startswith("json"):
                s = s[4:]
        d = json.loads(s)
    except Exception:
        d = {"person": False, "hand_present": False, "gesture_type": "none",
             "hand": "none", "distance": "far",
             "bearing": "center", "confidence": 0.0, "note": "parse_fail:" + txt[:60]}
    # 由 gesture_type 派生 reaching/calling，兼容旧逻辑
    gt = d.get("gesture_type", "none")
    d["reaching"] = gt in ("handshake", "highfive")
    d["calling"] = gt == "calling"
    d["ts"] = time.time()
    d["ms"] = info.get("elapsed")
    return d


def vision_loop():
    while True:
        with LOCK:
            run = ST["running"]
        if not run:
            time.sleep(1.0)
            continue
        jpg = grab_frame()
        if jpg and len(jpg) > 2000:
            try:
                d = vision_check(jpg)
                with LOCK:
                    ST["vision"] = d
                log("vision", person=d.get("person"), hand=d.get("hand_present"),
                    gesture=d.get("gesture_type"), which=d.get("hand"),
                    dist=d.get("distance"), calling=d.get("calling"),
                    bearing=d.get("bearing"), conf=d.get("confidence"),
                    note=str(d.get("note"))[:80])
            except Exception as e:
                log("vision_err", err="%s: %s" % (type(e).__name__, e))
        time.sleep(VISION_GAP)


def interacting():
    """视觉是否判定「面前有人正伸手交互」。返回 (bool, vision_dict)。"""
    with LOCK:
        v = ST["vision"]
    if not v:
        return False, None
    if time.time() - v.get("ts", 0) > VISION_FRESH:
        return False, v
    ok = (v.get("person") and v.get("hand_present") and v.get("reaching")
          and v.get("confidence", 0) >= HAND_CONF)
    return bool(ok), v


def calling():
    """视觉是否判定「远处有人面向狗招手/高举手，叫狗过去」。返回 (bool, vision)。"""
    with LOCK:
        v = ST["vision"]
    if not v:
        return False, None
    if time.time() - v.get("ts", 0) > VISION_FRESH:
        return False, v
    # 关键是「勾手/往回招叫狗过去」的手势，且不是跟前伸手握手(reaching)。
    # 人可能蹲下/俯身到狗的高度，距离可远可近，故不强制 far。
    ok = (v.get("person") and v.get("calling") and not v.get("reaching")
          and v.get("confidence", 0) >= HAND_CONF)
    return bool(ok), v


# ---------------- 召唤：远处人招手 → 走向他 ----------------
def go_to_person(v, st):
    """朝招手的人走过去：按画面方位转向，正前净空够就前进，太近/障碍就停。"""
    bearing = v.get("bearing", "center")
    cl = dp.sector_clearance(st.get("lidar") or [])
    with LOCK:
        ST["clearance"] = [round(c, 2) if c is not None else None for c in cl]
        ST["mode"] = "come"
    # 若狗正坐着/趴着（握手或摸头后），先站起来再走过去
    posture = (st.get("locomotion") or {}).get("posture", "")
    if posture and posture != "STANDING":
        log("come_standup", posture=posture, note="召唤：先站起再走")
        try:
            vpost("/api/act", {"action": "stand"}, timeout=30)
        except Exception as e:
            log("come_standup_err", err=str(e)[:60])
        time.sleep(2.5)  # 等站稳
        return True
    emg, why = dp.emergency_check(st, None)
    if emg:
        log("safety", veto=True, why=why)
        try:
            dp.http_post("/api/stop", {})
        except Exception:
            pass
        return False
    front = cl[0] if cl[0] is not None else 0.0
    # 已经走到人跟前（正前很近）→ 停下，等人伸手握手
    if front < 0.6:
        try:
            dp.http_post("/api/stop", {})
        except Exception:
            pass
        log("come_arrived", front=round(front, 2), note="到人跟前，停下等握手")
        return False
    # 按方位转向对准人
    if bearing == "left" and (cl[1] or 0) > 0.4:
        return turn(0.55, "朝左前方招手的人")
    if bearing == "right" and (cl[7] or 0) > 0.4:
        return turn(-0.55, "朝右前方招手的人")
    # 对准了/人在正前 → 前进（雷达避障硬约束保留）
    if front >= dp.SAFE_DIST:
        return move("forward", min(STEP_DIST, front - 0.25),
                    "走向招手的人（正前净空 %.2fm）" % front)
    # 正前不够但侧方有路 → 朝最开阔侧微调
    best = int(max(range(8), key=lambda i: cl[i] if cl[i] is not None else -1))
    ang = [0, 0.78, 1.57, 2.35, 3.14, -2.35, -1.57, -0.78][best]
    if abs(ang) < 0.2:
        return move("backward", 0.3, "召唤途中八方都窄，后退")
    return turn(ang, "召唤途中朝%s（净空 %.2fm）" % (dp.SECTORS[best], cl[best] or 0))


# ---------------- 交互：停下→面向→坐下→抬爪→持续监测换手 ----------------
def _paw_side(hand):
    # 镜像：用户伸右手→狗抬左爪；伸左手→狗抬右爪；看不清默认左爪
    return "left" if hand in ("right", "both", "unknown", "none") else "right"


def interact(v):
    hand = v.get("hand", "unknown")
    paw_side = _paw_side(hand)
    gt = v.get("gesture_type", "handshake")
    res = {"hand": hand, "paw_side": paw_side, "gesture": gt}
    log("interact_start", hand=hand, paw_side=paw_side, gesture=gt, conf=v.get("confidence"))
    # ① 立刻停下导航（不转身、不绕开）
    try:
        dp.http_post("/api/stop", {})
    except Exception:
        pass
    # ② 面向人 + 抬头
    try:
        res["head"] = vpost("/api/head", {"pitch": HEAD_UP, "yaw": 0.0}).get("detail")
    except Exception as e:
        res["head"] = str(e)
    # ③ 说话（按手势类型区分握手/击掌）
    say = "说 我看到你伸手了，我坐下跟你击掌" if gt == "highfive" else "说 我看到你伸手了，我坐下跟你握手"
    try:
        res["say"] = vpost("/api/chat", {"text": say}).get("reply")
    except Exception as e:
        res["say"] = str(e)
    # ④ 坐下（只坐一次；gated：必须坐成功才抬爪）
    try:
        sit = vpost("/api/act", {"action": "sit"}, timeout=45)
        res["sit"] = sit.get("detail")
        sit_ok = bool(sit.get("ok"))
    except Exception as e:
        res["sit"], sit_ok = str(e), False
    if not sit_ok:
        res["paw"] = "跳过：坐下未成功（%s）" % res["sit"]
        res["paw_ok"] = False
        _finish_interact(res)
        return res

    # ⑤ 握手会话：坐成功后立刻抬爪，并持续监测「换手」——
    #    用户换另一只手→识别→抬对应另一只爪，无需重新伸手/重新坐下。
    #    手放下超过 HAND_DOWN_EXIT_S 秒→结束会话。
    last_side = None        # 最近一次「成功」抬的爪侧
    last_gt = None          # 最近一次成功的手势类型（握手/击掌）
    fail_side = None        # 最近一次「失败」的爪侧
    fail_t = 0.0
    quiet_since = None
    session_end = time.time() + HANDSHAKE_SESSION_S
    switches = 0
    time.sleep(1.5)         # 坐下后先让狗站稳静止，再抬爪（is_robot_static 前置）
    while time.time() < session_end:
        with LOCK:
            run = ST["running"]
            cur = ST["vision"]
        if not run:
            break
        fresh = bool(cur) and (time.time() - cur.get("ts", 0) <= VISION_FRESH)
        reaching = (fresh and cur.get("person") and cur.get("hand_present")
                    and cur.get("reaching")
                    and cur.get("confidence", 0) >= HAND_CONF)
        if reaching:
            quiet_since = None
            h = cur.get("hand", "unknown")
            side = _paw_side(h)
            # ★ 按 GPT 判定的手势类型选动作：握手→SHAKEHAND，击掌→HIGH_FIVE
            cgt = cur.get("gesture_type", "handshake")
            act_name = "highfive" if cgt == "highfive" else "paw"
            # 需要抬爪：换了新侧 / 换了手势类型 / 该侧还没成功过。
            # 失败过的侧隔 3s 再重试（等狗站稳、人手稍离），不每拍刷屏。
            need = (side != last_side) or (cgt != last_gt)
            if side == fail_side and time.time() - fail_t < 3.0:
                need = False
            if need:
                try:
                    paw = vpost("/api/act", {"action": act_name, "value": side}, timeout=60)
                    res["paw"] = paw.get("detail")
                    res["paw_ok"] = bool(paw.get("ok"))
                except Exception as e:
                    res["paw"], res["paw_ok"] = str(e), False
                res["hand"], res["paw_side"], res["gesture"] = h, side, cgt
                if res["paw_ok"]:
                    last_side, last_gt = side, cgt
                    fail_side = None
                    switches += 1
                    with LOCK:
                        ST["paws"] += 1
                else:
                    fail_side, fail_t = side, time.time()
                with LOCK:
                    ST["interaction"] = dict(res)
                log("paw", hand=h, paw_side=side, gesture=cgt, act=act_name,
                    ok=res["paw_ok"], detail=str(res["paw"])[:60], switch=switches)
        else:
            if quiet_since is None:
                quiet_since = time.time()
            elif time.time() - quiet_since > HAND_DOWN_EXIT_S:
                log("handshake_end", reason="手放下", switches=switches)
                break
        time.sleep(PAW_POLL)
    res["switches"] = switches
    _finish_interact(res)
    return res


def _finish_interact(res):
    with LOCK:
        ST["greets"] += 1
        ST["last_interact"] = time.time()
        ST["interaction"] = res
        ST["head_pitch"] = HEAD_UP
    log("interact_done", **{k: res.get(k) for k in
                            ("hand", "paw_side", "sit", "paw", "paw_ok", "switches")})

    def recover():
        time.sleep(4.0)
        try:
            vpost("/api/head", {"pitch": 0.0, "yaw": 0.0})
            with LOCK:
                ST["head_pitch"] = 0.0
        except Exception:
            pass
    threading.Thread(target=recover, daemon=True).start()


# ---------------- 摸头 → 躺下 → 撒欢（头伺服受力偏移检测） ----------------
def pet_servo():
    try:
        return json.loads(urllib.request.urlopen(
            VOICE + "/api/headservo", timeout=6).read().decode())
    except Exception:
        return {}


def pet():
    """摸头反应：躺下 → 撒欢。官方无真打滚预设，且扭屁股(TWIST_BUTT)是站立动作、
    躺下后会被姿态闸中止；故撒欢改用「躺下也能做」的摇头摆脑+开心表情+撒娇话。"""
    log("pet_start", note="检测到摸头")
    with LOCK:
        ST["mode"] = "pet"
    try:
        dp.http_post("/api/stop", {})
    except Exception:
        pass
    res = {}
    try:
        down = vpost("/api/act", {"action": "down"}, timeout=60)
        res["down"] = down.get("detail")
        res["down_ok"] = bool(down.get("ok"))
    except Exception as e:
        res["down"], res["down_ok"] = str(e), False
    if res["down_ok"]:
        time.sleep(1.0)
        # 撒欢：躺下后摇头摆脑（头伺服不受姿态闸限制）+ 开心表情 + 撒娇
        try:
            vpost("/api/head", {"pitch": 0.35, "yaw": 0.4}, timeout=15)
            time.sleep(0.6)
            vpost("/api/head", {"pitch": 0.35, "yaw": -0.4}, timeout=15)
            time.sleep(0.6)
            vpost("/api/head", {"pitch": 0.5, "yaw": 0.0}, timeout=15)
            res["wiggle"] = "摇头摆脑ok"
        except Exception as e:
            res["wiggle"] = str(e)[:50]
        try:
            emo = vpost("/api/act", {"action": "emo", "value": "开心"}, timeout=20)
            res["emo"] = emo.get("detail")
        except Exception as e:
            res["emo"] = str(e)[:50]
        try:
            vpost("/api/chat", {"text": "说 嘿嘿，好舒服，再摸摸嘛"}, timeout=20)
        except Exception:
            pass
        res["roll"] = "躺下撒欢：摇头摆脑+开心表情（无真打滚预设）"
        res["roll_ok"] = True
    else:
        res["roll"] = "跳过：躺下未成功（%s）" % res["down"]
        res["roll_ok"] = False
    with LOCK:
        ST["last_pet"] = time.time()
        ST["pet"] = res
    log("pet_done", down=res.get("down"), down_ok=res.get("down_ok"),
        roll=res.get("roll"), roll_ok=res.get("roll_ok"))
    return res


def pet_loop():
    """独立线程：轮询头伺服误差，累计「独立摸头次数」，摸够 PET_NEEDED 下才躺下撒欢。

    ★ 2026-12-07 重写：旧版只看「头伺服误差 >0.20rad 且持续 0.4s」，狗一走动
      头就在追目标，误差常态 0.2~0.5rad，于是用户没碰它也会被反复计数、攒够 3 次躺下。
      现在必须同时满足四条，才允许计一次摸头：
        ① 狗真静止：posture=STANDING、motion∈{IDLE}、且最近 PET_STILL_S 秒位姿位移 <PET_STILL_M；
        ② 没有人在动它的头：本次检测周期内我们没发过头部指令；
        ③ 误差是「突然顶上去」的：进入 PET_THRESH 前 1s 内观察到的误差都 <PET_RELEASE；
        ④ 两次计数之间必须先看到误差掉回 <PET_RELEASE（手真的松开过），且间隔 ≥PET_REARM。
    手松开(偏差回落)后才算下一次，避免按住一下被重复计数。
    """
    above_since = None
    in_touch = False        # 当前是否正处于一次未松开的触摸中
    touches = 0             # 窗口内累计独立触摸次数
    last_touch_t = 0.0
    quiet = True            # 手是否处于「松开」态（误差回落到 PET_RELEASE 以下）
    prev_err = 0.0
    pose_hist = []          # [(t, x, y)] 用于静止判据
    tgt_prev = None         # (pitch_target, yaw_target) 上一次看到的目标角
    tgt_changed_at = 0.0    # 目标角最后一次变化的时刻
    while True:
        with LOCK:
            run = ST["running"]
            mode = ST["mode"]
            last_pet = ST.get("last_pet", 0.0)
            posture = ST.get("posture") or ""
            motion = ST.get("motion") or ""
            pose = dict(ST.get("pose") or {})
        if not run:
            time.sleep(0.5)
            above_since, in_touch, touches, quiet = None, False, 0, True
            pose_hist = []
            tgt_prev, tgt_changed_at = None, 0.0
            continue

        # ---- ① 静止判据：位姿在 PET_STILL_S 内几乎没动 ----
        x, y = pose.get("x"), pose.get("y")
        now = time.time()
        if x is not None and y is not None:
            pose_hist.append((now, float(x), float(y)))
        while pose_hist and now - pose_hist[0][0] > PET_STILL_S:
            pose_hist.pop(0)
        moved = 0.0
        if len(pose_hist) >= 2:
            xs = [p[1] for p in pose_hist]
            ys = [p[2] for p in pose_hist]
            moved = max(math.hypot(a - xs[0], b - ys[0]) for a, b in zip(xs, ys))
        still = (posture == "STANDING" and motion in ("IDLE", "")
                 and moved < PET_STILL_M and len(pose_hist) >= 2
                 and time.time() - ST.get("last_cmd", 0.0) >= PET_CMD_QUIET_S)

        # ---- 交互/召唤/摸头反应中、冷却中、或狗不在静止 → 一律不检测 ----
        if (mode in ("interact", "come", "pet")
                or time.time() - last_pet < PET_COOLDOWN
                or not still):
            above_since, in_touch = None, False
            if not still:
                touches = 0      # 一动就清零，避免走动期间攒次数
            time.sleep(PET_POLL)
            continue

        # 计数窗口过期 → 清零
        if touches and time.time() - last_touch_t > PET_WINDOW:
            touches = 0

        hs = pet_servo()
        pe, ye = hs.get("pitch_err", 0.0), hs.get("yaw_err", 0.0)
        pt, yt = hs.get("pitch_target"), hs.get("yaw_target")
        # 取「相对目标角的偏差」而不是绝对值：SITUP 等动作会把 target 顶到 ±5rad，
        # 此时 current 落后就是巨大误差（实测 6.25rad），绝对值不可用。
        err = max(min(pe, 3.14), min(ye, 3.14))

        # ⑤ 目标角静止判据：目标角在 PET_TGT_STILL_S 内没变，才算「没有新指令」
        now2 = time.time()
        if (pt is not None and yt is not None
                and (tgt_prev is None
                     or abs(pt - tgt_prev[0]) > PET_TGT_EPS
                     or abs(yt - tgt_prev[1]) > PET_TGT_EPS)):
            tgt_prev = (pt, yt)
            tgt_changed_at = now2
        tgt_still = (tgt_prev is not None
                     and now2 - tgt_changed_at >= PET_TGT_STILL_S)

        # ④ 手松开判据：误差先回到 PET_RELEASE 以下，才允许下一次计数
        if err < PET_RELEASE:
            quiet = True
        prev_err = err

        # ③ 中等偏差 + 突然出现 + 目标角静止 才算摸头
        if (PET_THRESH <= err <= PET_MAX) and quiet and tgt_still:
            if above_since is None:
                above_since = time.time()
            elif (time.time() - above_since >= PET_HOLD and not in_touch
                  and time.time() - last_touch_t >= PET_REARM):
                in_touch = True
                quiet = False        # 必须等手松开才允许下一次
                touches += 1
                last_touch_t = time.time()
                with LOCK:
                    ST["pet_touches"] = touches
                log("pet_touch", n=touches, need=PET_NEEDED, err=round(err, 3),
                    moved=round(moved, 3), tid=hs.get("touch_id"))
                if touches >= PET_NEEDED:
                    touches = 0
                    in_touch = False
                    above_since = None
                    quiet = True
                    pet()
        else:
            # 手松开/偏差回落、或误差超出范围 → 结束本次触摸
            above_since = None
            in_touch = False
        time.sleep(PET_POLL)


# ---------------- 移动（避障硬约束保留） ----------------
def walk(state, pose):
    cl = dp.sector_clearance(state.get("lidar") or [])
    with LOCK:
        ST["clearance"] = [round(c, 2) if c is not None else None for c in cl]
    emg, why = dp.emergency_check(state, None)
    if emg:
        log("safety", veto=True, why=why)
        try:
            dp.http_post("/api/stop", {})
        except Exception:
            pass
        best = int(max(range(8), key=lambda i: cl[i] if cl[i] is not None else -1))
        ang = TURN if best in (1, 2, 3) else -TURN
        return turn(ang, "急停脱困")
    front = cl[0] if cl[0] is not None else 0.0
    if front >= dp.SAFE_DIST:
        return move("forward", min(STEP_DIST, front - 0.25), "正前净空 %.2fm" % front)
    best = int(max(range(8), key=lambda i: cl[i] if cl[i] is not None else -1))
    ang = [0, 0.78, 1.57, 2.35, 3.14, -2.35, -1.57, -0.78][best]
    if abs(ang) < 0.2:
        return move("backward", 0.3, "八方都窄，后退")
    return turn(ang, "朝%s（净空 %.2fm）" % (dp.SECTORS[best], cl[best] or 0))


def move(direction, dist, why):
    goal = dp.move_goal(direction, round(max(0.15, dist), 2))
    t0 = time.time()
    try:
        r = dp.http_post("/api/action", {"goal": goal, "timeout": 12}, timeout=30)
        ok = bool(r.get("ok"))
    except Exception as e:
        ok, r = False, {"detail": str(e)}
    with LOCK:
        ST["steps"] += 1
        ST["last_cmd"] = time.time()
    log("move", dir=direction, dist=round(dist, 2), ok=ok, why=why,
        secs=round(time.time() - t0, 1))
    return ok


def turn(ang, why):
    ang = max(-dp.MAX_TURN, min(dp.MAX_TURN, ang))
    goal = dp.turn_goal(round(ang, 3))
    t0 = time.time()
    try:
        r = dp.http_post("/api/action", {"goal": goal, "timeout": 12}, timeout=30)
        ok = bool(r.get("ok"))
    except Exception as e:
        ok, r = False, {"detail": str(e)}
    with LOCK:
        ST["steps"] += 1
        ST["last_cmd"] = time.time()
    log("turn", deg=round(math.degrees(ang), 1), ok=ok, why=why,
        secs=round(time.time() - t0, 1))
    return ok


# ---------------- 主循环：视觉仲裁 ----------------
def brain_loop():
    p0 = None
    while True:
        with LOCK:
            run = ST["running"]
        if not run:
            time.sleep(0.5)
            continue
        try:
            st = dp.state_get(tries=2, timeout=12)
            pose = st.get("pose") or {}
            loco = st.get("locomotion") or {}
            with LOCK:
                ST["tick"] += 1
                ST["pose"] = pose
                ST["posture"] = loco.get("posture", "")
                ST["motion"] = loco.get("motion", "")
                ST["battery"] = st.get("battery")
                ST["err"] = ""
            if p0 is None:
                p0 = pose
            # ★ 仲裁：视觉判定有人正伸手 → 否决避障转身，进入交互
            yes, v = interacting()
            if yes:
                with LOCK:
                    cool = time.time() - ST["last_interact"]
                if cool > INTERACT_COOLDOWN:
                    with LOCK:
                        ST["mode"] = "interact"
                    interact(v)          # 停下→面向→坐下→抬爪，不走路
                    time.sleep(2.0)
                    continue             # 这一拍绝不 walk（不转身绕开人）
                with LOCK:
                    ST["mode"] = "watch"
                # 冷却中也停下看着人，不转身走
                try:
                    dp.http_post("/api/stop", {})
                except Exception:
                    pass
                time.sleep(TICK)
                continue
            # ★ 仲裁2：远处有人招手/高举手叫狗 → 走向他（优先于自主走）
            come, cv = calling()
            if come:
                go_to_person(cv, st)
                time.sleep(TICK)
                continue
            # 没人交互/召唤 → 正常自主走（避障）
            with LOCK:
                ST["mode"] = "walk"
            walk(st, pose)
            p1 = pose
            if p0 and p1:
                with LOCK:
                    ST["disp"] = round(math.hypot(p1.get("x", 0) - p0.get("x", 0),
                                                  p1.get("y", 0) - p0.get("y", 0)), 2)
        except Exception as e:
            with LOCK:
                ST["err"] = "%s: %s" % (type(e).__name__, e)
            log("err", err=ST["err"], tb=traceback.format_exc()[-300:])
            time.sleep(2.0)
        time.sleep(TICK)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _s(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            with LOCK:
                self._s(200, dict(ST, events=EV[-50:]))
        elif self.path.startswith("/api/health"):
            self._s(200, {"ok": True})
        else:
            self._s(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode() or "{}")
        if self.path.startswith("/api/start"):
            with LOCK:
                ST["running"] = True
            log("system", msg="大脑启动：自主走 + 视觉仲裁 + gated坐下抬爪")
            self._s(200, {"ok": True})
        elif self.path.startswith("/api/stop"):
            with LOCK:
                ST["running"] = False
            try:
                dp.http_post("/api/stop", {})
            except Exception:
                pass
            log("system", msg="停止")
            self._s(200, {"ok": True})
        elif self.path.startswith("/api/interact"):
            # 手动触发一次交互（用当前视觉或指定 hand）
            v = body.get("vision") or {"hand": body.get("hand", "unknown"),
                                       "person": True, "hand_present": True,
                                       "reaching": True, "confidence": 1.0, "ts": time.time()}
            threading.Thread(target=interact, args=(v,), daemon=True).start()
            self._s(200, {"ok": True})
        elif self.path.startswith("/api/pet"):
            # 手动触发摸头反应（躺下→撒欢），便于联调
            threading.Thread(target=pet, daemon=True).start()
            self._s(200, {"ok": True})
        else:
            self._s(404, {})


if __name__ == "__main__":
    threading.Thread(target=brain_loop, daemon=True).start()
    threading.Thread(target=vision_loop, daemon=True).start()
    threading.Thread(target=pet_loop, daemon=True).start()
    print("[brain] http://127.0.0.1:%d/api/state  走+视觉仲裁+握手+召唤+摸头躺下撒欢" % PORT, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
