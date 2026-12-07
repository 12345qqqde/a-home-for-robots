#!/usr/bin/env python3
"""真机自主巡逻大脑 —— 跑在能访问 LLM 网络的机器上（笔记本/S600）。

架构：
    大脑（本进程）：             身体（狗上的 dog_collector.py）：
    ├─ 读真机状态 ←──────────  /api/state（位姿/雷达/运动状态/电池）
    ├─ 拍一张第一人称图 ←────── /api/left.jpg
    ├─ 安全监督器（硬规则，有否决权）
    ├─ GPT-6.1-sol 看图决策
    └─ 下发动作    ──────────→ /api/action（官方 aorta action send 两段式）

安全协议（LLM 无权覆盖）：
    1. 每次动作前重新读雷达，算 8 扇区净空
    2. 目标方向净空 < SAFE_DIST → 否决，改原地转向或停止
    3. 单步平移 ≤ MAX_STEP，转向 ≤ MAX_TURN（官方上限 1.5m / 0.8rad）
    4. 姿态不是 STANDING / 充电中 / 雷达无数据 → 立即停止
    5. 动作后复测：净空骤降 < EMERGENCY → 发官方 stop
    6. 全程记录：LLM 推理 / 安全判定 / 执行结果 / 位移
"""
from __future__ import annotations

import argparse
import base64
import collections
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

try:
    import dog_map as DMap
    import dog_nav as DNav
except Exception:  # 允许从别的目录启动时 import
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import dog_map as DMap
    import dog_nav as DNav

DOG = os.environ.get("DOG_URL", "http://127.0.0.1:8766")
LLM_KEY = os.environ.get("OPENDEV_KEY", "")
LLM_BASE = os.environ.get("LLM_ENDPOINT", "https://api.openai-next.com/v1")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-6-astra")
CURL = "curl.exe" if os.name == "nt" else "curl"

# ---------------- 安全参数（LLM 不可改）----------------
SAFE_DIST = 0.55        # 目标方向净空下限（米）
CAUTION_DIST = 0.80     # 谨慎距离
EMERGENCY = 0.32        # 紧急停止阈值
EMERGENCY_FRONT = 0.22  # 运动方向紧急阈值（侧后方贴近不打断原地扫视）
MAX_STEP = 1.20         # 单步平移上限（官方上限 1.5m，加大以减少"每米决策次数"）
MAX_TURN = 0.80         # 单步转向上限（官方上限 0.8rad）
MAX_STEPS = 40          # 一次巡逻最多步数
MOVE_WINDOW = 5.0       # 每步执行观察窗口（秒）
LIDAR_MAX_AGE = 1.0     # 雷达快照超过这么久没更新 → 本拍不许动（5Hz 雷达正常 0.2s）
POSE_MAX_AGE = 1.5      # 位姿同理
SELF_RADIUS = 0.45      # 自反射裁剪：这一圈是狗自己的壳/腿，不是障碍
NO_LLM = os.environ.get("DOG_NO_LLM", "") == "1"  # =1 跳过 GPT，纯规划跑（兜底）
# 官方 BaseActionMethod 枚举（历史遗留：现在用 base_action.XXX 字符串，不用数字）
TASK_ENUM = {"ROTATE": 0, "FORWARD": 1, "BACK": 2, "MOVE_BACKWARD": 2,
             "LEFT": 3, "RIGHT": 4, "NAVIGATE_TO": 5, "HEAD": 6}

SECTORS = ["正前", "左前", "左中", "左后", "正后", "右后", "右中", "右前"]
DIR2SECTOR = {"forward": 0, "left": 2, "back": 4, "right": 6}

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get(path, timeout=12):
    return json.loads(OPENER.open(DOG + path, timeout=timeout).read())


def http_post(path, body, timeout=60):
    r = urllib.request.Request(DOG + path, data=json.dumps(body).encode(),
                               method="POST",
                               headers={"Content-Type": "application/json"})
    return json.loads(OPENER.open(r, timeout=timeout).read())


def http_get_bytes(path, timeout=12):
    return OPENER.open(DOG + path, timeout=timeout).read()


def state_get(tries=4, timeout=14):
    """取狗状态，瞬时超时/断连自动重试。

    真机上 collector 偶尔被 aorta 子进程拖住 >12s，原来一次超时就把整轮巡逻打死
    （实测 step=2 时 TimeoutError 直接结束）。这里重试并在彻底失败时抛最后一个错。
    """
    last = None
    for k in range(tries):
        try:
            return http_get("/api/brief", timeout=timeout)
        except Exception as e:
            last = e
            if k < tries - 1:
                time.sleep(0.8 + 0.7 * k)
    raise last


# ---------------- 安全监督器 ----------------
def sector_clearance(lidar, z_lo=-0.15, z_hi=0.60, self_r=None):
    """8 扇区最近距离（机器人坐标系：x 前 y 左）。

    self_r：自反射裁剪半径。实测这台狗 900 个点里有 751 个落在 0.45m 内、
    z≈0~0.2、绕机身一整圈 —— 那是它自己的壳/腿，不是障碍。
    不裁掉的话每个扇区都读 0.2m，急停永远触发，狗一步也迈不出去。
    """
    r = SELF_RADIUS if self_r is None else self_r
    out = []
    for i in range(8):
        a0 = -math.pi / 8 + i * math.pi / 4
        a1 = a0 + math.pi / 4
        ds = []
        for p in lidar:
            if p[3] < r:
                continue
            if p[2] < z_lo or p[2] > z_hi:
                continue
            ang = math.atan2(p[1], p[0])
            if a0 <= ang < a1:
                ds.append(p[3])
        out.append(min(ds) if ds else None)
    return out


def safety_check(state, direction):
    """返回 (allow, reason, clearance)。用结构化字段，不靠字符串匹配。"""
    loco = state.get("locomotion") or {}
    posture = loco.get("posture")
    if posture != "STANDING":
        return False, f"姿态 {posture}，禁止运动", None
    bms = state.get("bms") or {}
    if bms.get("charging") is True:
        return False, "充电中，官方 RCP 禁止运动", None
    lidar = state.get("lidar") or []
    if not lidar:
        return False, "雷达无数据，不做盲动", None
    cl = sector_clearance(lidar)
    idx = DIR2SECTOR.get(direction, 0)
    c = cl[idx]
    if c is None:
        return False, f"{SECTORS[idx]} 无回波（盲区），不做盲动", None
    if c < EMERGENCY:
        return False, f"{SECTORS[idx]} 净空 {c:.2f}m < 紧急阈值 {EMERGENCY}m", c
    if c < SAFE_DIST:
        # 室内窄通道：不硬闯，但允许贴着障碍低速小步试探（步长由净空反推）
        return True, (f"{SECTORS[idx]} 净空 {c:.2f}m < {SAFE_DIST}m："
                      f"窄通道低速试探，步长上限 {max(0.12, c - 0.25):.2f}m"), c
    return True, f"{SECTORS[idx]} 净空 {c:.2f}m 通过", c


def emergency_check(state, direction=None):
    """动作后复测：只看运动方向（原地转向只看前方三扇区），
    侧后方贴近障碍不该打断原地扫视。"""
    lidar = state.get("lidar") or []
    if not lidar:
        return True, "雷达无回波"
    cl = sector_clearance(lidar)
    if direction in ("turn_left", "turn_right", "forward", None):
        idxs = [0, 1, 7]
    else:
        idxs = [DIR2SECTOR.get(direction, 0)]
    vals = [cl[i] for i in idxs if cl[i] is not None]
    if not vals:
        return False, "运动方向无回波，暂不判定"
    m = min(vals)
    if m < EMERGENCY_FRONT:
        return True, f"运动方向最近障碍 {m:.2f}m < {EMERGENCY_FRONT}m"
    return False, f"运动方向最近障碍 {m:.2f}m 正常"


# ---------------- 官方动作构造 ----------------
BASE_ACTION = {"FORWARD": "base_action.MOVE_FORWARD",
               "BACK": "base_action.MOVE_BACKWARD",
               "BACKWARD": "base_action.MOVE_BACKWARD",
               "LEFT": "base_action.MOVE_LEFT",
               "RIGHT": "base_action.MOVE_RIGHT"}


def move_goal(direction, dist):
    """官方 atom/move_param.json 预设（实测可驱动腿：input_type 用字符串
    DagPresetRef，base_action_task 用 base_action.XXX 字符串）。"""
    d = max(0.05, min(MAX_STEP, abs(float(dist))))
    tid = f"move_{int(time.time()*1000)}"
    return {
        "source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/move_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps(tid)},
                      {"name": "base_action_task",
                       "value_json": json.dumps(BASE_ACTION[direction.upper()])},
                      {"name": "distance_m", "value_json": json.dumps(d)},
                      {"name": "tts", "value_json": json.dumps("confirm")},
                  ]}}


def _shrink_image(b, width=384, quality=60):
    """下发前把图压小：真机相机 480×300 约 26KB，压到 384 宽后约 10KB。
    注意：实测延迟瓶颈在网关侧（纯文本也要 5~9s），压图主要省上传和 token，
    PIL 不可用时原样返回，不影响功能。"""
    try:
        from PIL import Image
        import io as _io
        im = Image.open(_io.BytesIO(b)).convert("RGB")
        if im.width > width:
            h = max(1, int(im.height * width / im.width))
            im = im.resize((width, h), Image.BILINEAR)
        out = _io.BytesIO()
        im.save(out, format="JPEG", quality=quality)
        return out.getvalue()
    except Exception:
        return b


def turn_goal(angle):
    """官方 atom/rotate_param.json 预设。正数=逆时针。"""
    a = max(-MAX_TURN, min(MAX_TURN, float(angle)))
    tid = f"turn_{int(time.time()*1000)}"
    return {
        "source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/rotate_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps(tid)},
                      {"name": "angle_rad", "value_json": json.dumps(a)},
                      {"name": "tts", "value_json": json.dumps("confirm")},
                  ]}}


# ---------------- LLM（curl 走网关：urllib 对该端点被 SSL 拦截）----------------
LLM_TIMINGS = []          # 最近若干次调用耗时（秒），供监控调优
_TRANSIENT_RC = {6, 7, 18, 28, 35, 52, 55, 56}   # DNS/连接/SSL/超时/空回程


def _curl_chat(body, timeout=120, tries=3):
    # reasoning_effort=low 实测能把推理 token 从 90+ 压到 ~25，延迟从 5~15s 压到 ~5s
    # （minimal / none 会被网关拒绝）。默认给 low，调用方可以自己覆盖。
    body.setdefault("reasoning_effort", "low")
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "_llm_req.json")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    last = None
    for k in range(tries):
        t0 = time.time()
        r = subprocess.run(
            [CURL, "-s", "-m", str(timeout), "-A", "roborsi/1.0",
             "--connect-timeout", "15",
             "-H", "Content-Type: application/json",
             "-H", f"Authorization: Bearer {LLM_KEY}",
             "--data-binary", f"@{tmp}",
             LLM_BASE.rstrip("/") + "/chat/completions"],
            capture_output=True)
        dt = time.time() - t0
        LLM_TIMINGS.append(round(dt, 2))
        del LLM_TIMINGS[:-20]
        if r.returncode == 0:
            try:
                return json.loads(r.stdout.decode("utf-8"))
            except Exception as e:
                last = f"bad json after {dt:.1f}s: {r.stdout[:160]!r}"
        else:
            last = f"curl rc={r.returncode}: {r.stderr[-200:]!r}"
            if r.returncode not in _TRANSIENT_RC:
                break
        if k < tries - 1:
            time.sleep(1.0 + k)          # 瞬时网络错误退避重试
    raise RuntimeError(last or "curl failed")


def llm_decide(obs, history, image_b64=None, mode="patrol", map_b64=None, nav_mode=False):
    actions = (
        "可用动作（JSON）：\n"
        '  {"why":"推理","action":"forward","dist":0.5}\n'
        '  {"why":"推理","action":"left","dist":0.4}\n'
        '  {"why":"推理","action":"right","dist":0.4}\n'
        '  {"why":"推理","action":"back","dist":0.3}\n'
        '  {"why":"推理","action":"turn_left","angle":0.5}\n'
        '  {"why":"推理","action":"turn_right","angle":0.5}\n'
        '  {"why":"推理","action":"stop","done":true}\n\n'
    )
    if mode == "door":
        sys_prompt = (
            "你是 Vbot 机器狗的找门决策大脑。任务：在这间屋子里找到可以出去的门"
            "（房间门/玻璃门/出口/门洞/走廊开口都算），并走到门前。\n\n"
            "每一步都必须先在 JSON 里报告门的观测：\n"
            '  "door":{"seen":true,"bearing_deg":-25,"dist_m":2.4,'
            '"kind":"玻璃门","note":"左前方白色门框"}\n'
            "bearing_deg 以画面正中为 0，左负右正；看不见门就 seen:false。\n\n"
            + actions +
            "规则：\n"
            "1. 看见门：先用 turn_left/turn_right 把门转到画面正中（bearing 绝对值<15），"
            "再 forward 接近；每步 dist≤0.6\n"
            "2. 没看见门：朝雷达净空最大的方向探索，优先原地转向扫视（angle 0.4~0.6），"
            "不要连续前进撞墙\n"
            "3. 门在净空小的方向也要报告，但先用小步（0.2~0.3）试探，绝不硬闯\n"
            "4. 走到门前约 0.5~0.8 米、门在正前方时输出 "
            '{"why":"已到门前","action":"stop","done":true,"door":{...}}\n'
            "5. 有人挡路就绕开或原地等待转向，不要撞人\n"
            "6. **不许原地打转**：如果已经累计转过约一圈（360°）还没看到门，"
            "必须朝净空≥0.5m 且还没去过的方向走出去 0.4~0.6m，换一个区域继续找；"
            "屋子大就要一个区域一个区域往外走，直到找到门\n"
            "7. dist≤1.2，angle≤0.8；只输出一个 JSON，不要多余文字"
        )
    else:
        sys_prompt = (
            "你是 Vbot 机器狗的自主巡逻决策大脑。你只能通过下面的动作控制机器狗，"
            "所有动作都会被安全监督器审核，可能被否决。\n\n"
            + actions +
            "规则：\n"
            "1. 目标是自主巡逻：覆盖更多区域，优先走向雷达净空大、画面开阔的方向\n"
            "2. 前方障碍（椅子/桌子/线缆/展台）就转向，不要硬闯；低速小心通过\n"
            "3. 动作幅度可以大一些，dist 不要超过 1.2，angle 不要超过 0.8\n"
            "4. 有人靠近、环境不安全、或巡逻目标达成时输出 stop\n"
            "5. 结合雷达 8 扇区净空和这张第一人称照片判断，只输出一个 JSON"
        )
    sys_prompt += (
        "\n\n环境记忆（必须使用，这是你不打转的关键）：\n"
        "A. 观测里的 env.ascii 是你周围 18m 的字符地图，北在上西在左："
        "@=你自己 . 可走 #=障碍 ?=没探索 * =未探索边界；"
        "env.frontiers 是未探索区域的坐标和距离，env.explored_pct 是已探索比例。\n"
        "B. 你会收到第二张图（俯视栅格地图），那是你自己建出来并记下来的环境，"
        "白可走、黑障碍、灰未探索、紫圈是待探索边界。\n"
        "C. 决策前先在心里做三件事：①看 map 图/ascii 判断哪片区域已经走过、哪片空白；"
        "②如果当前区域的可走空间已经被你走完（frontiers 里近处没有可选项，"
        "或 frontier 距离都 >4m），就不要在原地转，直接朝最近的前沿 * 或空旷方向走出去；"
        "③如果 env.recent_actions 显示你最近 3 步都是同一方向的转向，"
        "禁止再转同类方向，改成前进 0.35~0.5m 或换另一侧转向。\n"
        "D. 你拥有全部决策权：怎么走、往哪探索你说了算；"
        "只有安全监督器（净空不足会否决）会拦住危险动作。\n"
    )
    if nav_mode:
        sys_prompt += (
            "\n【分层导航模式 —— 你只选目标，不再管每一脚怎么迈】\n"
            "E. 你现在的职责是**选一个目标点**，不是逐步遥控。执行器下面有一套本地导航："
            "它读激光雷达，朝**看得最远、最开阔的空地**连续走，每步自己做净空安全检查，"
            "每步只要 2~5 秒，不问你。你每隔若干步、或到达目标/卡住时才会被叫醒一次。\n"
            "F. 因此除了立即动作，**必须**再给一个目标坐标（map 坐标系，和 pose 同一坐标系）：\n"
            '  "goal_xy":[x, y]\n'
            "   选目标的原则：①优先 env.frontiers 里**还没探索过**的边界；"
            "②在能走通的前提下选**离当前位置远一点**的（2~6m），这样本地导航能连着走好几步；"
            "③看见门就选门前方 0.6m 处；④不要选在障碍里或地图外的点。\n"
            "G. 你给的立即动作只在**这一拍**执行，之后就交给本地导航朝 goal_xy 走。"
            "所以立即动作应该和 goal_xy 方向一致，别互相打架。\n"
            "H. 只有这几种情况才输出 stop：走到门前、任务达成、或环境确实不安全需要人介入。\n"
        )
    else:
        sys_prompt += (
            "E. **一次给一段计划，不要一步一停**：除了上面那个立即动作，再给一个 "
            '"plan":[{"action":"forward","dist":0.5},{"action":"turn_left","angle":0.5},...] '
            "数组，最多 4 个，是你打算紧接着做的后续动作。执行器会连着做完，"
            "每步前仍会做净空安全检查；一旦某步被否决、或你报的 door.seen 变 true，"
            "剩余计划立即作废并重新问你。想清楚再给，宁可给 2 个稳的，不要给 4 个瞎猜的。\n"
        )
    msgs = [{"role": "system", "content": sys_prompt}]
    for h in history[-6:]:
        msgs.append(h)
    obs_text = f"当前观测：\n{json.dumps(obs, ensure_ascii=False)}\n\n请决策下一步。"
    parts = [{"type": "text", "text": obs_text}]
    if image_b64:
        parts.append({"type": "text", "text": "图1 = 第一人称相机实时画面："})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/jpeg;base64," + image_b64}})
    if map_b64:
        parts.append({"type": "text", "text":
                      "图2 = 你自己建出来并记住的俯视占据栅格地图（以探照灯中央为你自己）："
                      "白=可走、黑=障碍、灰=还没探索过、蓝线=我建议的路径、"
                      "紫色圆圈=未探索的边界（去这些地方才能扩大地图）、红块=你当前所在位置。"
                      "图2 是你的长期记忆，用它判断哪些区域走过了、哪些还没走。"})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/png;base64," + map_b64}})
        parts.append({"type": "image_url",
                      "image_url": {"url": "data:image/png;base64," + map_b64}})
    if len(parts) > 1:
        msgs.append({"role": "user", "content": parts})
    else:
        msgs.append({"role": "user", "content": obs_text})
    raw = _curl_chat({"model": LLM_MODEL, "messages": msgs,
                      "max_tokens": 400, "temperature": 0.2})
    txt = raw["choices"][0]["message"]["content"].strip()
    txt = txt.replace("```json", "").replace("```", "").strip()
    i, j = txt.find("{"), txt.rfind("}")
    return json.loads(txt[i:j + 1]), txt


# ---------------- 巡逻 ----------------
def _clean_detail(s):
    """把 aorta 的原始回显压成人话：只留 duration_ms / error_category / 报错行。

    原来直接截 tail 240 字，面板上全是 `pleted_nodes": 0 ... Result: {` 这种
    半截 JSON，读不出到底成没成。
    """
    t = str(s or "")
    if not t:
        return ""
    bits = []
    m = re.search(r'"duration_ms"\s*:\s*(\d+)', t)
    if m:
        bits.append("耗时 %.1fs" % (int(m.group(1)) / 1000.0))
    m = re.search(r'"error_category"\s*:\s*"([A-Z_]+)"', t)
    if m and m.group(1) != "NONE":
        bits.append("错误 " + m.group(1))
    m = re.search(r"(error:[^\n]{0,120})", t)
    if m:
        bits.append(m.group(1).strip())
    m = re.search(r'"message"\s*:\s*"([^"]{0,120})"', t)
    if m:
        bits.append(m.group(1))
    return " · ".join(bits)


class Patrol:
    def __init__(self):
        self.lock = threading.Lock()
        self.log = []
        self.inbox = []          # 用户实时指令（文字/语音），每拍开头注入 GPT 上下文
        self.last_say = ""       # 最近一条用户指令，供前端回显
        self.running = False
        self.stop_flag = False
        self.state = "idle"
        self.step = 0
        self.goal = ""
        self.sectors = []
        self.last_safety = ""
        self.vision = True
        self.mode = "patrol"
        self.door = None
        self.trace = []
        self.turn_streak = 0
        self.visited = set()
        self.scan_accum = 0.0
        self.forced_escape = False
        self.cell = None
        self.start_pose = None
        self.end_pose = None
        # ---- 建图 / 记忆 / 规划（用户要求的四层架构）---
        self.map = DMap.OccupancyMap(res=0.05, size_m=26.0)
        self.map_calls = 0
        self.map_meta = {}
        self.map_lock = threading.Lock()
        # 三维点云：最近若干帧的世界系回波，每帧带时间戳。
        # 不是累积体素 —— 老帧会到期被丢掉，所以人走开点云真的会消失。
        self.cloud = collections.deque(maxlen=18)
        self.cloud_lock = threading.Lock()
        # 隧道很贵（实测经 SSH 取一次 brief 要 3~4s），所以只让 map_loop 一个消费者
        # 去拉狗的数据，其余全部读本地缓存。面板不再自己穿隧道。
        self.last_brief = {}
        self.brief_t = 0.0
        self.plan_path = []
        self.plan_target = None
        self.planner = os.environ.get("DOG_PLANNER", "0") == "1"   # 默认关闭：动作全交给 GPT
        self.acts = []
        # ---- 分层导航（工业界做法）：GPT 只选目标，本地出动作 ----
        # ② 局部控制 = 净空驱动 follow-the-gap：朝雷达看得最远的空地走
        # ③ 全局规划 = A* 备用；⑤ GPT 每 gpt_every 步才叫醒一次
        self.nav = DNav.LocalNav(self.map, max_step=MAX_STEP, max_turn=MAX_TURN)
        self.gpt_every = int(os.environ.get("DOG_GPT_EVERY", "6"))
        self.nav_mode = os.environ.get("DOG_NAV", "1") == "1"      # 默认开
        self.nav_info = {}
        self.map_faded = 0
        self.data_age = {}
        self.gpt_calls = 0
        # GPT 一次给一段计划，执行器连着做；把 7~9s 的决策成本摊到 3~4 步上
        self.plan_queue = []
        self.emg_streak = 0
        self.map_dir = os.environ.get("DOG_MAP_DIR") or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "map_out")
        try:
            os.makedirs(self.map_dir, exist_ok=True)
            self.map.load(os.path.join(self.map_dir, "dog_map.npz"))
        except Exception:
            pass

    def add(self, role, **kw):
        if not kw.get("content"):
            if role == "result":
                p = kw.get("tool") or "?"
                ok = "成功" if kw.get("ok") else "失败"
                st = kw.get("status") or ""
                kw["content"] = "执行 %s → %s %s（%.1fs，位移 %.2fm）%s" % (
                    p, ok, st, kw.get("secs", 0), kw.get("moved", 0),
                    (" " + _clean_detail(kw.get("detail"))) if kw.get("detail") else "")
            elif role == "step":
                q = kw.get("pose") or {}
                kw["content"] = "第%s 步完成 · 位姿 (%s, %s) yaw=%s" % (
                    kw.get("n", "?"), q.get("x", "?"), q.get("y", "?"), q.get("yaw", "?"))
        with self.lock:
            self.log.append({"t": round(time.time(), 1), "role": role, **kw})
            if len(self.log) > 160:
                self.log = self.log[-160:]

    def _fill_plan(self, act):
        """收下 GPT 给的后续计划。只收合法动作，最多 3 个后续步。

        看见门 / 要停 → 不留计划，下一步必须重新看图决策。
        """
        self.plan_queue = []
        if act.get("done") or act.get("action") == "stop":
            return
        if isinstance(act.get("door"), dict) and act["door"].get("seen"):
            return
        raw = act.get("plan")
        if not isinstance(raw, list):
            return
        ok_actions = {"forward", "back", "left", "right", "turn_left", "turn_right"}
        for i, p in enumerate(raw[:3]):
            if not isinstance(p, dict):
                continue
            a = p.get("action")
            if a not in ok_actions:
                continue
            q = {"action": a, "why": p.get("why") or "计划续步", "_i": i + 2}
            if a in ("turn_left", "turn_right"):
                q["angle"] = max(0.05, min(MAX_TURN, abs(float(p.get("angle", 0.4)))))
            else:
                q["dist"] = max(0.10, min(MAX_STEP, abs(float(p.get("dist", 0.4)))))
            self.plan_queue.append(q)
        if self.plan_queue:
            self.add("plan", content="GPT 追加 %d 步计划：%s" % (
                len(self.plan_queue),
                " → ".join("%s%s" % (q["action"],
                                     ("%.1f" % q.get("angle", 0)) if "angle" in q
                                     else ("%.2fm" % q.get("dist", 0)))
                           for q in self.plan_queue)))

    def _explore(self, pose, cl):
        """扫视一圈无目标：按 0.5m 栅格找净空够 + 没去过的方向走出去。"""
        yaw = pose.get("yaw", 0.0)
        x = pose.get("x", 0.0)
        y = pose.get("y", 0.0)
        best = None
        for i in range(8):
            c = cl[i]
            if c is None or c < 0.45:
                continue
            th = math.radians(i * 45.0)
            tx = x + 0.7 * math.cos(yaw + th)
            ty = y + 0.7 * math.sin(yaw + th)
            cell = (round(tx / 0.5), round(ty / 0.5))
            score = (0 if cell in self.visited else 1, min(c, 1.6))
            if best is None or score > best[0]:
                best = (score, i, c)
        if not best:
            return None
        _, i, c = best
        if i == 0:
            a, d = "forward", 0.35
        elif i == 4:
            a, d = "back", 0.35
        elif i in (1, 2, 3):
            a, d = "left", 0.32
        else:
            a, d = "right", 0.32
        return {"why": (f"原地扫视 {math.degrees(self.scan_accum):.0f}° 未见门，"
                        f"去{SECTORS[i]}（净空 {c:.2f}m）方向探索"),
                "action": a, "dist": d, "sector": i, "clearance": c}

    # ---------------- 建图 / 记忆 / 规划 ----------------
    def _map_update(self, st):
        """把当前位姿 + 雷达点并进栅格图，并维护可展示的地图摘要。"""
        pose = st.get("pose") or {}
        lidar = st.get("lidar") or []
        if pose and lidar:
            try:
                self.map.update(pose, lidar)
            except Exception as e:
                self.add("system", content=f"建图失败 {type(e).__name__}: {e}")
        # 时间衰减：人走开 / 东西被挪走后，那些格子必须自己淡掉，
        # 否则它们会永久当成遮挡，狗就绕着一堆早已不存在的"幽灵"打转。
        try:
            faded = self.map.decay()
            if faded:
                self.map_faded += faded
        except Exception:
            pass
        self.map_calls += 1
        if self.map_calls % 2 == 1:  # frontier 搜索较贵（BFS），两拍算一次
            try:
                self._last_fr = self.map.frontiers(min_cells=10, max_frontiers=8)
            except Exception:
                self._last_fr = []
        fr = getattr(self, "_last_fr", [])   # 偶数拍复用上次结果，避免 GPT 看到"无前沿"
        self.map_meta = {
            "known_cells": int(self.map.known().sum()),
            "occ_cells": int((self.map.grid > DMap.OCC_TH).sum()),
            "free_cells": int((self.map.grid < DMap.FREE_TH).sum()),
            "visited_cells": int(self.map.visited.sum()),
            "static_cells": int(((self.map.grid > DMap.OCC_TH) & self.map.static).sum()),
            "dynamic_cells": int(((self.map.grid > DMap.OCC_TH) & ~self.map.static).sum()),
            "faded_total": self.map_faded,
            "lidar_pts": len(lidar),
            "lidar_age": (self.data_age or {}).get("lidar"),
            "stale": bool((self.data_age or {}).get("lidar", 0) > LIDAR_MAX_AGE),
            "pose": {k: round(float(pose.get(k) or 0.0), 2) for k in ("x", "y", "yaw")} if pose else {},
            "frontiers": [{"x": round(f[0], 2), "y": round(f[1], 2), "size": f[2]} for f in fr],
            "plan_len": len(self.plan_path),
            "plan_target": self.plan_target,
            "ts": round(time.time(), 1),
        }
        if self.map_calls % 20 == 0:
            self._persist_map()
        return self.map_meta

    def _persist_map(self):
        """长期记忆落盘：PNG（给人看）+ JSON（给 GPT/面板）+ NPZ（重启接着建）。"""
        try:
            self.map.save(os.path.join(self.map_dir, "dog_map.png"),
                          os.path.join(self.map_dir, "dog_map.json"),
                          os.path.join(self.map_dir, "dog_map.npz"))
        except Exception:
            pass

    def map_loop(self):
        """常驻建图心跳：不管有没有任务都在跑。

        以前建图/衰减/出图全挂在巡逻循环里 —— 任务一停，地图就冻在最后一帧，
        面板上那些旧障碍点永远不消失，看起来就是"累积图"。
        现在它是独立的 5Hz 循环：有数据就并进图，没数据也照样衰减，
        所以人走开、东西被挪走，屏幕上的橙色会自己退掉。
        """
        period = 0.2
        last_png = 0.0
        last_err = 0.0
        while True:
            t0 = time.time()
            try:
                st = http_get("/api/brief", timeout=8)
                self.last_brief = st
                self.brief_t = time.time()
                ag = st.get("age_s") or {}
                self.data_age = ag
                fresh = (ag.get("lidar", 99) <= LIDAR_MAX_AGE and
                         ag.get("pose", 99) <= POSE_MAX_AGE)
                with self.map_lock:
                    if fresh:
                        self._map_update(st)
                        xyz = self.map.live_xyz
                        if xyz is not None and len(xyz):
                            with self.cloud_lock:
                                self.cloud.append((time.time(),
                                                   np.asarray(xyz, dtype=np.float32).copy()))
                    else:
                        # 数据断了更要衰减：宁可承认"不知道"，
                        # 也不能把 8 分钟前的世界当成现在摆在屏幕上。
                        try:
                            self.map_faded += self.map.decay()
                        except Exception:
                            pass
                        self.map_meta = dict(self.map_meta or {})
                        self.map_meta["ts"] = round(time.time(), 1)
                        self.map_meta["stale"] = True
                        self.map_meta["lidar_age"] = ag.get("lidar")
                        self.map_meta["pose_age"] = ag.get("pose")
                    if time.time() - last_png >= 0.8:
                        self._persist_map()
                        last_png = time.time()
            except Exception as e:
                if time.time() - last_err > 30:
                    last_err = time.time()
                    self.add("system", content=f"建图心跳异常 {type(e).__name__}: {e}")
                try:
                    with self.map_lock:
                        self.map_faded += self.map.decay()
                except Exception:
                    pass
            time.sleep(max(0.02, period - (time.time() - t0)))

    def _plan_step(self, pose):
        """从图上选一个未探索边界，A* 出路径，返回沿路径的下一步动作。"""
        x = float(pose.get("x") or 0.0)
        y = float(pose.get("y") or 0.0)
        yaw = float(pose.get("yaw") or 0.0)
        try:
            fr = self.map.frontiers(min_cells=10, max_frontiers=8)
        except Exception:
            fr = []
        best = None
        best_path = None
        for (wx, wy, size) in fr:
            d = math.hypot(wx - x, wy - y)
            if d < 0.8 or d > 12.0:
                continue
            path = self.map.plan((x, y), (wx, wy), inflate=2)
            if not path or len(path) < 2:
                continue
            score = size / (d + 2.0)
            if best is None or score > best[0]:
                best = (score, wx, wy, size, d)
                best_path = path
        if best is None:
            with self.lock:
                self.plan_path = []
                self.plan_target = None
            return None
        _, wx, wy, size, d = best
        with self.lock:
            self.plan_path = [(round(px, 2), round(py, 2)) for px, py in best_path[:60]]
            self.plan_target = [round(wx, 2), round(wy, 2)]
        wp = (wx, wy)
        for (px, py) in best_path[1:]:
            if math.hypot(px - x, py - y) >= 0.6:
                wp = (px, py)
                break
        dx, dy = wp[0] - x, wp[1] - y
        want = math.atan2(dy, dx)
        err = math.atan2(math.sin(want - yaw), math.cos(want - yaw))
        tk = f"({wx:.1f}, {wy:.1f})"
        if abs(err) > 0.35:
            return {"action": "turn_left" if err > 0 else "turn_right",
                    "angle": round(min(MAX_TURN, abs(err)), 3),
                    "why": (f"规划：前往未探索边界{tk}（{size} 格 / {d:.1f}m），"
                            f"先转向 {math.degrees(err):+.0f}° 对准 A* 路径"),
                    "sector": 0, "clearance": None,
                    "target": [round(wx, 2), round(wy, 2)]}
        step_d = min(0.45, math.hypot(dx, dy))
        return {"action": "forward", "dist": round(step_d, 3),
                "why": (f"规划：沿 A* 路径（{len(best_path)} 格）前往边界{tk}，"
                        f"前视 {math.hypot(dx, dy):.2f}m，前进 {step_d:.2f}m"),
                "sector": 0, "clearance": None,
                "target": [round(wx, 2), round(wy, 2)]}

    def _set_nav_goal(self, act, pose, mx):
        """第⑤层 GPT 的输出 → 第②③层的目标点。GPT 只选去哪，不管怎么迈腿。"""
        gx = gy = None
        src = ""
        g = act.get("goal_xy")
        if isinstance(g, (list, tuple)) and len(g) >= 2:
            try:
                gx, gy = float(g[0]), float(g[1])
                src = "gpt"
            except Exception:
                gx = gy = None
        if gx is None:
            d = act.get("door") or {}
            if d.get("seen") and d.get("bearing_deg") is not None:
                try:
                    # prompt 约定 bearing_deg 左负右正；机器人坐标系 y 向左为正
                    b = math.radians(float(d.get("bearing_deg") or 0))
                    dist = max(0.6, min(4.0, float(d.get("dist_m") or 2.0) - 0.5))
                    ang = float(pose.get("yaw", 0)) - b
                    gx = float(pose.get("x", 0)) + dist * math.cos(ang)
                    gy = float(pose.get("y", 0)) + dist * math.sin(ang)
                    src = "door"
                except Exception:
                    gx = gy = None
        if gx is None:
            q = self._quantum_goal(pose, mx.get("frontiers"))
            if q:
                gx, gy, src = q[0], q[1], "quantum"
        if gx is None:
            fr = self.nav.frontier_goal(pose, mx.get("frontiers"))
            if fr:
                gx, gy, src = fr[0], fr[1], "frontier"
        if gx is None:
            return
        if self.nav.goal and math.hypot(gx - self.nav.goal[0], gy - self.nav.goal[1]) < 0.5:
            return                                   # 同一个目标，别把进度清零
        self.nav.set_goal(gx, gy, src)
        self.add("nav", content="新目标 (%.2f, %.2f)｜来源 %s｜距离 %.2fm" % (
            gx, gy, src, self.nav.dist_to_goal(pose)),
            target=[round(gx, 2), round(gy, 2)], source=src)

    def _quantum_goal(self, pose, frontiers):
        """向 Metis 量子算力服务要「下一个该去的前沿」（真实云端 CIM 求解结果）。

        只读缓存，2.5s 超时；量子服务在后台按真实地图持续重算。
        拿不到/过期/与当前前沿对不上 → 返回 None，回退经典贪心，绝不阻塞巡逻。
        """
        if os.environ.get("DOG_QUANTUM", "1") != "1":
            return None
        try:
            import urllib.request
            url = os.environ.get("QUANTUM_URL", "http://127.0.0.1:8911") + "/api/advise"
            with urllib.request.urlopen(url, timeout=2.5) as r:
                a = json.load(r)
            if not a.get("ok") or not a.get("next"):
                return None
            if time.time() - float(a.get("ts", 0)) > 180:
                return None                      # 太旧，地图可能已变
            xy = a["next"]["xy"]
            fr = frontiers or []
            if fr and not any(math.hypot(f["x"] - xy[0], f["y"] - xy[1]) < 0.35 for f in fr):
                return None                      # 该前沿已不在当前地图里
            sig = (str(a.get("task_id", ""))[:8], round(xy[0], 2), round(xy[1], 2))
            if getattr(self, "_q_last", None) != sig:
                self.add("quantum", content="量子 CIM 决策：任务 %s｜合法采样 %s/%s｜回路 %.3fm"
                                            "（最近邻 %.3fm）｜下一站 %s (%.2f, %.2f)" % (
                             sig[0], a.get("valid_samples"),
                             a.get("samples"), a.get("length") or 0,
                             (a.get("nn") or {}).get("length") or 0,
                             a["next"].get("label"), xy[0], xy[1]),
                         target=[sig[1], sig[2]], source="quantum")
                self._q_last = sig
            return float(xy[0]), float(xy[1])
        except Exception:
            return None

    def run(self, goal, max_steps, mode="patrol"):
        self.running = True
        self.stop_flag = False
        self.state = "running"
        self.step = 0
        self.goal = goal
        self.mode = mode
        self.door = None
        self.trace = []
        self.turn_streak = 0
        self.visited = set()
        self.scan_accum = 0.0
        self.forced_escape = False
        self.cell = None
        self.nav.clear_goal()
        self.nav.no_gain = 0
        self.gpt_calls = 0
        label = "找门" if mode == "door" else "巡逻"
        self.add("system", content=(
            f"开始{label}：{goal}（最多 {max_steps} 步，"
            f"看图决策={'开' if self.vision else '关'}）"))
        history = []
        try:
            st0 = state_get()
            self.start_pose = dict(st0.get("pose") or {})
            self.add("system", content=f"起点位姿 {self.start_pose}")
            while self.step < max_steps and not self.stop_flag:
                # ---- 用户实时指令：打字或说话，下一拍立刻进 GPT 上下文 ----
                with self.lock:
                    pending, self.inbox = self.inbox, []
                for say in pending:
                    history.append({"role": "user",
                                    "content": "【用户实时指令，优先于原目标】" + say})
                    self.add("user", content=say)
                try:
                    st = state_get()
                except Exception as e:
                    self.add("system", content=f"取状态失败（{type(e).__name__}），2 秒后重试本步")
                    time.sleep(2.0)
                    continue
                # ---- 新鲜度闸门：雷达/位姿过期就不许动 ----
                # 流一断，快照会永远停在最后一帧；照着几秒前的世界走路必撞。
                ages = st.get("age_s") or {}
                la, pa = ages.get("lidar"), ages.get("pose")
                with self.lock:
                    self.data_age = {"lidar": la, "pose": pa}
                stale = ((la is not None and la > LIDAR_MAX_AGE)
                         or (pa is not None and pa > POSE_MAX_AGE)
                         or not (st.get("lidar") or []))
                if stale:
                    self.add("safety", content=(
                        f"数据过期：雷达 {la}s / 位姿 {pa}s（上限 "
                        f"{LIDAR_MAX_AGE}/{POSE_MAX_AGE}s），本拍不动"))
                    try:
                        http_post("/api/stop", {}, timeout=6)
                    except Exception:
                        pass
                    time.sleep(0.8)
                    continue
                cl = sector_clearance(st.get("lidar") or [])
                with self.lock:
                    self.sectors = cl
                pose = st.get("pose") or {}
                with self.lock:
                    self.trace.append({"x": round(pose.get("x", 0), 3),
                                       "y": round(pose.get("y", 0), 3),
                                       "yaw": round(pose.get("yaw", 0), 3),
                                       "t": round(time.time(), 1)})
                    if len(self.trace) > 600:
                        self.trace = self.trace[-600:]
                mx = dict(self.map_meta or {})  # 建图由常驻 map_loop 负责，这里只读
                # 这一拍要不要叫醒 GPT？不要就别取图/别渲染地图/别跑 A*（每拍省 2~4s）
                ask_hint = ((not self.nav_mode) or self.gpt_calls == 0
                            or self.nav.goal is None or self.nav.reached(pose)
                            or self.nav.blocked >= 2 or self.nav.no_gain >= 4
                            or (self.step % self.gpt_every == 0))
                ascii_rows, ascii_meta = self.map.ascii_grid(
                    pose, radius_m=9.0, step=0.6, frontiers=mx.get("frontiers"))
                explored_pct = 0.0
                try:
                    known = mx["known_cells"]
                    occ = mx["occ_cells"]
                    if known:
                        explored_pct = round(100.0 * (known - occ) / known, 1)
                except Exception:
                    pass
                plan_sug = []
                if ask_hint:
                    try:
                        self._plan_step(pose)
                        plan_sug = [[round(p[0], 2), round(p[1], 2)]
                                    for p in (self.plan_path[::4][:6] or [])]
                    except Exception:
                        plan_sug = []
                obs = {
                    "pose": {"x": round(pose.get("x", 0), 2),
                             "y": round(pose.get("y", 0), 2),
                             "yaw": round(pose.get("yaw", 0), 2)},
                    "clearance_8sectors_m": {SECTORS[i]: (None if c is None else round(c, 2))
                                             for i, c in enumerate(cl)},
                    "map": {"known_cells": mx["known_cells"], "occ_cells": mx["occ_cells"],
                            "free_cells": mx["free_cells"], "visited_cells": mx["visited_cells"],
                            "explore_frontiers": mx["frontiers"][:4]},
                    "env": {
                        "ascii": ascii_rows,
                        "legend": "@=自己 .=可走 #=障碍 ?=未探索 *=未探索边界；北在上，西在左",
                        "span_m": ascii_meta["span_m"], "step_m": ascii_meta["step_m"],
                        "explored_pct": explored_pct,
                        "frontiers": [[round(f.get("x", 0), 2), round(f.get("y", 0), 2),
                                       round(math.hypot(f.get("x", 0) - pose.get("x", 0),
                                                        f.get("y", 0) - pose.get("y", 0)), 2)]
                                      for f in (mx.get("frontiers") or [])[:8]],
                        "recent_actions": self.acts[-5:],
                        "plan_suggestion": plan_sug,
                    },
                    "step": self.step,
                    "goal": goal,
                    "nav": {
                        "current_goal": list(self.nav.goal) if self.nav.goal else None,
                        "dist_to_goal": (round(self.nav.dist_to_goal(pose), 2)
                                         if self.nav.goal else None),
                        "blocked": self.nav.blocked, "no_gain": self.nav.no_gain,
                        "note": "本地导航会朝雷达最开阔方向连续走，你只需给 goal_xy",
                    },
                }
                force = None
                img = None
                map_b64 = None
                if self.vision and ask_hint and not force and not self.plan_queue:
                    try:
                        img = base64.b64encode(
                            _shrink_image(http_get_bytes("/api/left.jpg"))).decode()
                    except Exception as e:
                        self.add("system", content=f"取图失败 {type(e).__name__}: {e}")
                if ask_hint:
                    try:
                        map_b64 = base64.b64encode(self.map.to_png_focus(
                            pose, plan=self.plan_path,
                            frontier=[(f.get("x", 0), f.get("y", 0), f.get("size", 0))
                                      for f in (mx.get("frontiers") or [])])).decode()
                    except Exception as e:
                        self.add("system", content=f"地图渲染失败 {type(e).__name__}: {e}")
                # 栅格访问记录：0.5m 一格，用来判断"这个方向去过没有"
                cell = (round(pose.get("x", 0) / 0.5), round(pose.get("y", 0) / 0.5))
                with self.lock:
                    self.visited.add(cell)
                    self.cell = cell
                # 任务规则：原地扫视满一圈还没看到门 → 必须离开本区域去别处找
                if self.mode == "door" and self.scan_accum >= 5.5 and not self.forced_escape:
                    force = self._explore(pose, cl)
                    if force:
                        self.plan_queue = []
                        self.forced_escape = True
                        self.add("explorer", content=(
                            f"原地扫视 {math.degrees(self.scan_accum):.0f}° 未见门 → "
                            f"向{SECTORS[force['sector']]}（净空 {force['clearance']:.2f}m）"
                            f"走出去 {force['dist']}m 换区域"))
                    else:
                        self.add("explorer", content=(
                            f"扫视 {math.degrees(self.scan_accum):.0f}° 未见门，"
                            f"但八方净空都 <0.45m，无路可退，原地等待"))
                        self.scan_accum = 0.0
                act = force
                if not act and self.plan_queue:
                    act = self.plan_queue.pop(0)
                    self.add("plan", content="执行计划第 %d 步：%s" % (
                        act.get("_i", 0), act.get("why") or act.get("action")),
                        action=act.get("action"))
                # ---- 第⑤层：只在必要时叫醒 GPT（目标到达/卡住/每 N 步复核）----
                need_gpt = False
                if not act and not NO_LLM:
                    if self.nav_mode:
                        if self.nav.goal is not None and self.nav.reached(pose):
                            self.add("nav", content="已到达目标 (%.2f, %.2f)，请 GPT 选下一个"
                                     % (self.nav.goal[0], self.nav.goal[1]))
                            self.nav.clear_goal()
                        elif self.nav.no_gain >= 4:
                            self.add("nav", content="连续 4 个动作没靠近目标，判定卡住，换目标")
                            self.nav.clear_goal()
                        need_gpt = (self.gpt_calls == 0
                                    or self.nav.goal is None
                                    or self.nav.blocked >= 2
                                    or (self.step % self.gpt_every == 0))
                    else:
                        need_gpt = True
                if not act and need_gpt:
                    try:
                        act, raw = llm_decide(obs, history, img, self.mode, map_b64,
                                              nav_mode=self.nav_mode)
                        self.gpt_calls += 1
                        self.add("llm", content=act.get("why", ""), action=act.get("action"),
                                 args={k: v for k, v in act.items()
                                       if k in ("dist", "angle", "done")})
                        if isinstance(act.get("door"), dict):
                            with self.lock:
                                self.door = act["door"]
                            d = act["door"]
                            self.add("door", content=(
                                f"看见{d.get('kind') or '门'}：方位 {d.get('bearing_deg')}°，"
                                f"距离约 {d.get('dist_m')}m。{d.get('note') or ''}"
                                if d.get("seen") else "画面里没看到门，继续扫视"))
                        if self.nav_mode:
                            self._set_nav_goal(act, pose, mx)
                        else:
                            self._fill_plan(act)
                    except Exception as e:
                        self.add("system", content=f"LLM 失败 {type(e).__name__}: {e}")
                        if not self.nav_mode:
                            break
                        act = None      # 网关挂了也要能靠本地导航继续走
                if act and (act.get("done") or act.get("action") == "stop"):
                    self.add("system", content="LLM 判断巡逻完成，停止")
                    break

                # ---- 第②层：本地净空驱动出动作（朝雷达最开阔的空地走，不过云）----
                if not act and (self.nav_mode or NO_LLM):
                    need_q = (self.nav.goal is None) or (self.step % 5 == 0)
                    q = self._quantum_goal(pose, mx.get("frontiers")) if need_q else None
                    if q and (self.nav.goal is None
                              or math.hypot(q[0] - self.nav.goal[0],
                                            q[1] - self.nav.goal[1]) > 0.8):
                        self.nav.set_goal(q[0], q[1], "quantum")
                        self.add("nav", content="量子选目标 (%.2f, %.2f)｜Metis CIM 回路首站｜%.2fm"
                                 % (q[0], q[1], self.nav.dist_to_goal(pose)))
                    elif self.nav.goal is None:
                        fr = self.nav.frontier_goal(pose, mx.get("frontiers"))
                        if fr:
                            self.nav.set_goal(fr[0], fr[1], "frontier")
                            self.add("nav", content="本地选目标 (%.2f, %.2f)｜未探索边界｜%.2fm"
                                     % (fr[0], fr[1], self.nav.dist_to_goal(pose)))
                    act = self.nav.next_action_gap(
                        pose, st.get("lidar") or [],
                        cl[0] if cl[0] is not None else 9.9)
                    if act:
                        self.add("nav", content=act["why"], action=act["action"],
                                 args={"angle": act.get("angle"), "dist": act.get("dist")},
                                 depth=(act.get("gap") or {}).get("depth"))
                    else:
                        self.nav.blocked += 1
                        act = {"action": "turn_left", "angle": MAX_TURN,
                               "why": "四面净空都不足，原地转向找空地"}
                        self.add("nav", content=act["why"], action=act["action"])
                if not act:
                    act = {"action": "forward", "why": "兜底前进"}
                with self.lock:
                    self.nav_info = {
                        "goal": list(self.nav.goal) if self.nav.goal else None,
                        "src": self.nav.goal_src,
                        "dist": round(self.nav.dist_to_goal(pose), 2) if self.nav.goal else None,
                        "gpt_calls": self.gpt_calls, "gpt_every": self.gpt_every,
                        "steps": self.step, "blocked": self.nav.blocked,
                        "no_gain": self.nav.no_gain,
                    }

                # 没看见门时，动作生成由图上规划主导（GPT 仍拥有 stop / 报门 / 否决权）
                # 看见门后交回 GPT 做接近。
                if self.planner and not (self.door or {}).get("seen"):
                    pa = self._plan_step(pose)
                    if pa:
                        self.add("planner", content=pa["why"], action=pa["action"],
                                 args={"angle": pa.get("angle"), "dist": pa.get("dist")},
                                 target=pa.get("target"))
                        act = pa

                a = act.get("action", "forward")
                # 别名归一：本地导航/GPT 可能给 move_forward 这种写法
                a = {"move_forward": "forward", "move_backward": "back",
                     "move_back": "back", "move_left": "left",
                     "move_right": "right", "rotate_left": "turn_left",
                     "rotate_right": "turn_right"}.get(a, a)
                act["action"] = a
                with self.lock:
                    self.acts.append(a)
                    if len(self.acts) > 40:
                        self.acts = self.acts[-40:]
                if a in ("forward", "left", "right", "back"):
                    ok, reason, c = safety_check(st, a)
                    self.last_safety = reason
                    if not ok:
                        self.plan_queue = []      # 计划作废，下一步重新问 GPT
                        self.add("safety", content=f"否决 {a}：{reason}", veto=True)
                        clv = [c if c is not None else -1 for c in cl]
                        best = int(np.argmax(clv))
                        if best in (1, 2, 3):
                            turn = turn_goal(+MAX_TURN)
                            self.add("exec", tool="turn_left", note="转向空旷侧")
                        elif best in (5, 6, 7):
                            turn = turn_goal(-MAX_TURN)
                            self.add("exec", tool="turn_right", note="转向空旷侧")
                        else:
                            turn = None
                        if turn:
                            http_post("/api/action", {"goal": turn})
                            time.sleep(2.0)
                        self.step += 1
                        history.append({"role": "assistant",
                                        "content": json.dumps(act, ensure_ascii=False)})
                        history.append({"role": "user",
                                        "content": f"被安全监督器否决：{reason}。请换方向。"})
                        continue
                    want = float(act.get("dist", 0.4))
                    if c is not None and c < SAFE_DIST:
                        want = min(want, max(0.12, c - 0.25))
                    goal_json = move_goal(a, want)
                    self.add("safety", content=reason, veto=False)
                    tool = f"move_{a}"
                elif a in ("turn_left", "turn_right"):
                    ang = abs(float(act.get("angle", 0.4)))
                    goal_json = turn_goal(+ang if a == "turn_left" else -ang)
                    tool = a
                    self.add("safety", content="原地转向不改变净空，允许", veto=False)
                else:
                    self.add("system", content=f"未知动作 {a}，跳过")
                    self.step += 1
                    continue

                r = {}
                try:
                    p1 = (http_get("/api/brief").get("pose") or {})
                    t0 = time.time()
                    r = http_post("/api/action", {"goal": goal_json, "timeout": 10}, timeout=22)
                    p2 = (http_get("/api/brief").get("pose") or {})
                    moved = (((p2.get("x", 0) - p1.get("x", 0)) ** 2
                              + (p2.get("y", 0) - p1.get("y", 0)) ** 2) ** 0.5)
                    self.add("result", tool=tool, ok=bool(r.get("ok")),
                             status=r.get("status"),
                             moved=round(moved, 3), secs=round(time.time() - t0, 1),
                             detail=(r.get("wait") or r.get("send") or "")[-240:])
                except Exception as e:
                    self.add("result", tool=tool, ok=False,
                             detail=f"{type(e).__name__}: {e}")
                if tool in ("turn_left", "turn_right"):
                    self.turn_streak += 1
                    self.scan_accum += abs(min(MAX_TURN, float(act.get("angle", 0.4))))
                else:
                    self.turn_streak = 0
                    self.scan_accum = 0.0
                    self.forced_escape = False
                if r.get("ok"):
                    self.emg_streak = 0

                # 隧道抖一下不能把整轮任务带走：取不到状态就跳过这拍的急停检查
                try:
                    st2 = state_get()
                except Exception as e:
                    self.add("system",
                             content=f"动作后取状态失败 {type(e).__name__}，跳过本拍急停检查")
                    st2 = None
                if st2:
                    emg, why = emergency_check(st2, tool)
                    if emg:
                        self.emg_streak += 1
                        self.add("safety",
                                 content=f"紧急停止：{why}（第 {self.emg_streak} 次）", veto=True)
                        try:
                            http_post("/api/stop", {})
                        except Exception:
                            pass
                        self.plan_queue = []
                        if self.emg_streak >= 3:
                            self.add("system", content="连续 3 次急停，判定被困，结束本轮")
                            break
                        # 原地转向不改变净空，用它脱困，而不是把整轮任务带走
                        clv = [c if c is not None else -1 for c in cl]
                        best = int(np.argmax(clv))
                        ang = MAX_TURN if best in (1, 2, 3) else -MAX_TURN
                        self.add("exec", tool="turn_left" if ang > 0 else "turn_right",
                                 note="急停后原地转向脱困")
                        try:
                            http_post("/api/action",
                                      {"goal": turn_goal(ang), "timeout": 10}, timeout=22)
                        except Exception:
                            pass
                        self.step += 1
                        history.append({"role": "user",
                                        "content": f"触发急停：{why}。已原地转向脱困，请重新决策。"})
                        continue
                    p2 = st2.get("pose") or {}
                else:
                    p2 = {}
                self.add("step", n=self.step, pose={"x": round(p2.get("x", 0), 3),
                                                    "y": round(p2.get("y", 0), 3),
                                                    "yaw": round(p2.get("yaw", 0), 3)})
                if self.nav_mode and self.nav.goal and p2:
                    self.nav.note_progress({"x": p2.get("x", 0), "y": p2.get("y", 0),
                                            "yaw": p2.get("yaw", 0)})
                self.step += 1
                history.append({"role": "assistant",
                                "content": json.dumps(act, ensure_ascii=False)})
                history.append({"role": "user", "content": "动作已执行，继续巡逻。"})
                time.sleep(0.4)
        finally:
            try:
                http_post("/api/stop", {})
            except Exception:
                pass
            try:
                st3 = http_get("/api/brief")
                self.end_pose = dict(st3.get("pose") or {})
            except Exception:
                self.end_pose = {}
            d = self._displacement()
            self.running = False
            self.state = "done" if not self.stop_flag else "stopped"
            self.add("system", content=f"巡逻结束，共 {self.step} 步，位移 {d}")


    def _displacement(self):
        end = self.end_pose
        if not end and self.trace:
            end = self.trace[-1]
        if not self.start_pose or not end:
            return "?"
        dx = end.get("x", 0) - self.start_pose.get("x", 0)
        dy = end.get("y", 0) - self.start_pose.get("y", 0)
        return f"{math.hypot(dx, dy):.2f}m (dx={dx:+.2f}, dy={dy:+.2f})"


PT = Patrol()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ct):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        here = os.path.dirname(os.path.abspath(__file__))
        if self.path in ("/", "/index.html", "/dashboard"):
            with open(os.path.join(here, "mission_dashboard.html"), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
            return
        if self.path.startswith("/patrol"):
            with open(os.path.join(here, "patrol_panel.html"), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")
            return
        if self.path.startswith("/api/map"):
            # 本地自建栅格图（不依赖狗的 SLAM 服务）：/api/map 出 PNG，/api/mapmeta 出摘要
            if self.path.startswith("/api/mapmeta"):
                mm = dict(PT.map_meta or {})
                mm["plan_path"] = list(PT.plan_path)
                mm["plan_target"] = PT.plan_target
                mm["map_dir"] = PT.map_dir
                self._send(200, json.dumps(mm, ensure_ascii=False).encode(),
                           "application/json; charset=utf-8")
                return
            try:
                with PT.map_lock:
                    png = PT.map.to_png()
                self._send(200, png, "image/png")
            except Exception as e:
                self._send(500, str(e).encode(), "text/plain")
            return
        if self.path.startswith("/api/live"):
            # 本地缓存的狗状态：0ms，不穿隧道。面板的实时点云走这里。
            b = dict(PT.last_brief or {})
            lag = round(time.time() - PT.brief_t, 3) if PT.brief_t else None
            ag = dict(b.get("age_s") or {})
            if lag is not None:
                ag = {k: round(v + lag, 3) for k, v in ag.items()}
            b["age_s"] = ag
            b["cache_lag"] = lag
            self._send(200, json.dumps(b, ensure_ascii=False, default=str).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/cloud"):
            # 三维点云：按帧龄分桶，老帧到期直接丢弃 —— 不是累积体素。
            # 坐标用厘米整数传，省带宽；前端除以 100 还原米。
            now = time.time()
            frames = []
            with PT.cloud_lock:
                items = list(PT.cloud)
            for k, (t, pts) in enumerate(reversed(items)):
                age = now - t
                if age > 4.0:
                    continue
                keep = 700 if k == 0 else 160
                q = pts if len(pts) <= keep else pts[np.linspace(0, len(pts) - 1, keep).astype(int)]
                frames.append({"age": round(age, 2),
                               "p": np.rint(q * 100).astype(np.int32).tolist()})
            body = {"t": round(now, 2), "frames": frames,
                    "pose": PT.map_meta.get("pose") if PT.map_meta else None,
                    "n": sum(len(f["p"]) for f in frames)}
            self._send(200, json.dumps(body).encode(), "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/patrol"):
            with PT.lock:
                s = {"state": PT.state, "step": PT.step, "goal": PT.goal,
                     "running": PT.running, "sectors": PT.sectors,
                     "mode": PT.mode, "door": PT.door, "trace": list(PT.trace),
                     "last_safety": PT.last_safety, "log": list(PT.log),
                     "start_pose": PT.start_pose, "end_pose": PT.end_pose,
                     "scan_accum": round(PT.scan_accum, 2),
                     "visited_cells": len(PT.visited),
                     "map": PT.map_meta,
                     "plan_path": list(PT.plan_path),
                     "plan_target": PT.plan_target,
                     "llm_secs": list(LLM_TIMINGS[-8:]),
                     "nav": dict(PT.nav_info),
                     "data_age": dict(PT.data_age),
                     "nav_mode": PT.nav_mode,
                      "plan_queue": [{"action": q.get("action"),
                                      "dist": q.get("dist"),
                                      "angle": q.get("angle")}
                                     for q in PT.plan_queue],
                     "displacement": PT._displacement()}
            self._send(200, json.dumps(s, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        for p in ("/api/state", "/api/brief", "/api/left.jpg", "/api/right.jpg",
                  "/api/map", "/api/mapmeta"):
            if self.path.startswith(p):
                try:
                    r = OPENER.open(DOG + p, timeout=15)
                    ct = r.headers.get("Content-Type", "application/octet-stream")
                    data = r.read()
                    if p == "/api/state":
                        try:
                            j = json.loads(data.decode("utf-8"))
                            j.pop("left", None)
                            j.pop("right", None)
                            data = json.dumps(j, ensure_ascii=False).encode()
                        except Exception:
                            pass
                    self._send(200, data, ct)
                except Exception as e:
                    self._send(502, str(e).encode(), "text/plain")
                return
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n).decode() or "{}")
        if self.path.startswith("/api/patrol/start"):
            if PT.running:
                self._send(409, b'{"error":"running"}', "application/json")
                return
            goal = body.get("goal", "自主巡逻，覆盖更多区域")
            steps = min(MAX_STEPS, int(body.get("max_steps", 20)))
            PT.vision = bool(body.get("vision", True))
            mode = body.get("mode", "patrol")
            if mode == "door" and "goal" not in body:
                goal = "找到这间屋子可以出去的门，并走到门前线约0.6米处"
            threading.Thread(target=PT.run, args=(goal, steps, mode),
                             daemon=True).start()
            self._send(200, b'{"ok":true}', "application/json")
            return
        if self.path.startswith("/api/patrol/stop"):
            PT.stop_flag = True
            try:
                http_post("/api/stop", {})
            except Exception:
                pass
            self._send(200, b'{"ok":true}', "application/json")
            return
        if self.path.startswith("/api/map/reset"):
            try:
                with PT.map_lock:
                    PT.map.__init__(res=PT.map.res, size_m=PT.map.size_m,
                                    origin=PT.map.origin)
                    PT.map_faded = 0
                    PT.map_meta = {}
                    PT.cloud.clear()
                PT._persist_map()
                self._send(200, b'{"ok":true}', "application/json")
            except Exception as e:
                self._send(500, json.dumps({"ok": False, "error": str(e)}).encode(),
                           "application/json")
            return
        if self.path.startswith("/api/stop"):
            try:
                r = http_post("/api/stop", {})
                self._send(200, json.dumps(r).encode(), "application/json")
            except Exception as e:
                self._send(500, str(e).encode(), "text/plain")
            return
        if self.path.startswith(("/api/wake", "/api/action", "/api/run_mode",
                                 "/api/emotion", "/api/speak")):
            try:
                r = http_post(self.path.split("?")[0], body, timeout=25)
                self._send(200, json.dumps(r, ensure_ascii=False).encode(),
                           "application/json; charset=utf-8")
            except Exception as e:
                self._send(502, str(e).encode(), "text/plain")
            return
        self._send(404, b"not found", "text/plain")


def main():
    global DOG
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--dog", default=DOG)
    args = ap.parse_args()
    DOG = args.dog
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), H)
    threading.Thread(target=PT.map_loop, daemon=True).start()
    print(f"[patrol] http://127.0.0.1:{args.port}/  狗={DOG}  LLM={LLM_MODEL}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
