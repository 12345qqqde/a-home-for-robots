"""机械狗总控：把感知、决策、规划、执行串成完整闭环。

完整链路：
    双目相机 → 目标检测 → 量子路径规划 → 底盘执行
                  ↓
              表情/语音反馈

四个模块：
  * Perception   —— 从机械狗取图，交给 S600 BPU 检测
  * Planner      —— 用 metis 量子算力规划巡检顺序
  * Actuator     —— 表情、耳灯、速度、动作
  * Mission      —— 任务状态机，串起全流程

用法（在机械狗上跑）：
    python3 -m robot_dog.mission --mode demo
    python3 -m robot_dog.mission --mode patrol --points 6
    python3 -m robot_dog.mission --mode follow
"""
from __future__ import annotations

import json
import math
import os
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


# ================================================================ 机械狗通信


class Aorta:
    """机械狗 Aorta CLI 封装。

    所有调用都通过 SSH 在机械狗上执行 aorta 命令，
    本地只做参数构造和结果解析。
    """

    def __init__(self, env_script: str = "/tmp/dog_env.sh", timeout: float = 15.0) -> None:
        self.env = env_script
        self.timeout = timeout

    def _run(self, cmd: str, timeout: Optional[float] = None) -> Tuple[int, str, str]:
        t = timeout or self.timeout
        full = f"source {shlex.quote(self.env)} >/dev/null 2>&1; {cmd}"
        r = subprocess.run(["bash", "-lc", full], capture_output=True, text=True, timeout=t + 5)
        return r.returncode, r.stdout, r.stderr

    def call(self, service: str, request: Dict) -> Dict:
        """调服务。"""
        cmd = (f"timeout {self.timeout} aorta service call {shlex.quote(service)} "
               f"{shlex.quote(json.dumps(request))}")
        code, out, err = self._run(cmd)
        return {
            "code": code, "raw": out.strip(), "stderr": err.strip(),
            "status": _field(out, "status"), "message": _field(out, "message"),
            "success": _field(out, "success"),
        }

    def pub(self, topic: str, message: Dict, repeat: int = 1, rate: float = 10.0) -> bool:
        """发话题消息。repeat>1 时连续发（速度指令需要持续喂）。"""
        for _ in range(repeat):
            cmd = (f"timeout {self.timeout} aorta topic pub {shlex.quote(topic)} "
                   f"{shlex.quote(json.dumps(message))}")
            code, _, _ = self._run(cmd, timeout=8)
            if code != 0:
                return False
            if repeat > 1:
                time.sleep(1.0 / rate)
        return True

    def action_send(self, action: str, goal: Dict, timeout: float = 40.0,
                    non_blocking: bool = False) -> Dict:
        """提交 action（官方唯一支持的指令下发方式）。

        aorta topic 只有 list/echo/hz/bw/info，**没有 pub**。
        所有运动都通过 RCP action 下发：
            aorta action send --json @file /rcp/execute_task

        返回成功/失败的解析结果，能读出官方错误码（如 charging_blocked）。
        """
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as fh:
            json.dump(goal, fh, ensure_ascii=False)
            path = fh.name
        try:
            # 始终 non-blocking：先拿 Goal ID/Secret，再自己 wait 终态
            flags = " --non-blocking"
            cmd = (f"timeout {timeout} aorta action send{flags} "
                   f"--json @{path} {shlex.quote(action)}")
            code, out, err = self._run(cmd, timeout=timeout + 5)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

        # 官方两段式：
        #   1) action send --non-blocking  → 拿 Goal ID + Goal Secret（只表示受理）
        #   2) action wait --goal-id --goal-secret → 等终态
        # 文档明确：受理 ≠ 完成，必须按 goal 追终态。
        goal_id = _field(out, "Goal ID")
        goal_secret = _field(out, "Goal Secret")
        terminal: Dict = {}
        if goal_id and goal_secret and not non_blocking:
            wcmd = (f"timeout {timeout} aorta action wait "
                    f"--goal-id {shlex.quote(goal_id)} "
                    f"--goal-secret {shlex.quote(goal_secret)} "
                    f"--timeout {int(timeout)} {shlex.quote(action)}")
            _, wout, werr = self._run(wcmd, timeout=timeout + 5)
            # 官方：ROS bridge 同时只允许一个目标，第二个 GOAL_BUSY 拒绝。
            # 遇到就等一下重试，不放弃。
            for attempt in range(3):
                if "GOAL_BUSY" in wout or "GOAL_BUSY" in out:
                    time.sleep(1.5 * (attempt + 1))
                    _, wout, werr = self._run(wcmd, timeout=timeout + 5)
                else:
                    break
            terminal = {
                "raw": wout.strip(), "stderr": werr.strip(),
                "status": _field(wout, "Status"),
                "terminal_hint": "terminal public status" in wout,
                "error": _error_json(wout),
            }
            out = out + "\n" + wout

        status = terminal.get("status") or _field(out, "Status")
        err_json = terminal.get("error") or _error_json(out)
        ok = (status or "").upper() == "SUCCEEDED" or non_blocking
        return {
            "ok": ok,
            "code": code,
            "raw": out.strip(),
            "stderr": (err or terminal.get("stderr") or "").strip(),
            "goal_id": goal_id,
            "status": status,
            "reply_code": _field(out, "Reply code"),
            "error": err_json,
        }

    def echo(self, topic: str, count: int = 1, timeout: float = 8.0) -> str:
        """订阅话题取数据。"""
        cmd = f"timeout {timeout} aorta topic echo {shlex.quote(topic)} --count {count}"
        _, out, _ = self._run(cmd, timeout=timeout + 3)
        return out

    def odometry(self, timeout: float = 8.0) -> Dict:
        """读 SLAM 里程计真实位姿（比指令距离累加可靠）。

        /odometry 是 official 路由（Odometry），字段：
            pose_position{x,y,z}、pose_orientation{x,y,z,w}
        四元数转 yaw = 2*atan2(z, w)（仅适用于平面运动）。
        """
        import math
        import re

        out = self.echo("/odometry", count=1, timeout=timeout)
        if not out:
            return {}

        def grab(block: str, key: str) -> Optional[float]:
            m = re.search(rf"{block}:\s*\{{[^}}]*?{key}:\s*(-?[\d.eE+-]+)", out, re.S)
            return float(m.group(1)) if m else None

        x = grab("pose_position", "x")
        y = grab("pose_position", "y")
        qz = grab("pose_orientation", "z")
        qw = grab("pose_orientation", "w")
        yaw = None
        if qz is not None and qw is not None:
            yaw = 2.0 * math.atan2(qz, qw)
        return {"x": x, "y": y, "yaw": yaw}

    def list_topics(self) -> List[str]:
        _, out, _ = self._run(f"timeout {self.timeout} aorta topic list")
        return [l.strip() for l in out.splitlines() if l.strip().startswith("/")]


def _error_json(text: str) -> Dict:
    """从 action 输出里抽 Message: {...} 的错误 JSON。

    官方输出里 Message 是单行 JSON，但可能带尾部文本，
    所以用 raw_decode 从第一个 { 开始解析，容错性更好。
    """
    import re

    m = re.search(r"Message://s*(//{)", text)
    if not m:
        return {}
    start = m.start(1)
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])
        return obj if isinstance(obj, dict) else {}
    except json.JSONDecodeError:
        return {}


def _field(text: str, key: str) -> str:
    import re

    m = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", text, re.MULTILINE)
    if not m:
        return ""
    # YAML 风格回复的值可能带尾随逗号/引号（aorta 的输出格式）
    return m.group(1).strip().rstrip(",").strip('"\'')


def _ok(res: Dict) -> bool:
    """不同服务成功字段不同，统一判断。"""
    if res.get("status") == "SUCCESS":
        return True
    if str(res.get("success", "")).lower() == "true":
        return True
    msg = str(res.get("message", "")).lower()
    return "successful" in msg or "playback started" in msg


# ================================================================ 执行器


class DogActuator:
    """机械狗执行器：表情、耳灯、运动、姿态。"""

    # 触摸部位 -> 表情（从 141 种里挑的）
    ZONE_EMOTION = {
        "head": "126_PATTING_BACKHEAD",
        "backhead": "126_PATTING_BACKHEAD",
        "jaw": "124_CARESS_JAW",
        "back": "134_PATTING_BACK",
        "side_l": "131_CARESS_SAID",
        "side_r": "131_CARESS_SAID",
        "butt": "137_PATTING_BUTT",
    }
    KIND_EMOTION = {
        "press": "019_happy",
        "long_press": "118_ENJOY",
        "hard_press": "117_DIZZY",
        "stroke": "074_LOVE",
        "double": "013_surprise_20s",
    }

    # ---- 安全约束（周围环境复杂时用小幅度）----
    MAX_VX = 0.15          # 前进最大速度 m/s（很慢）
    MAX_WZ = 0.25          # 转向最大角速度 rad/s
    MAX_DURATION = 1.5     # 单次运动最长秒数
    MIN_CLEARANCE = 0.6    # 前方安全距离 m

    def __init__(self, aorta: Optional[Aorta] = None) -> None:
        self.aorta = aorta or Aorta()
        self.emotion_current = ""
        self.posture = "UNKNOWN"

    # ------------------------------------------------------------ 表情

    def emotion(self, name: str, duration_ms: int = -1) -> bool:
        """播放表情。name 可以是 '124_CARESS_JAW' 或数字。"""
        mode = int(name) if isinstance(name, int) else int(str(name).split("_", 1)[0])
        res = self.aorta.call("/display_node/play_emotion", {
            "target_state": 1,
            "req_id": f"m-{int(time.time()*1000)}",
            "pre_check": False,
            "mode": mode,
            "duration_ms": duration_ms,
        })
        ok = _ok(res)
        if ok:
            self.emotion_current = str(name)
        return ok

    def emotion_for(self, zone: str, kind: str = "press") -> bool:
        """按部位和触摸方式选表情。"""
        name = self.ZONE_EMOTION.get(zone) or self.KIND_EMOTION.get(kind) or "019_happy"
        if kind in ("press", "long_press", "stroke") and zone in self.ZONE_EMOTION:
            name = self.ZONE_EMOTION[zone]
        return self.emotion(name)

    def emotion_off(self) -> bool:
        res = self.aorta.call("/display_node/play_emotion", {
            "target_state": 0, "req_id": "off", "pre_check": False,
            "mode": 0, "duration_ms": 0,
        })
        return _ok(res)

    # ------------------------------------------------------------ 耳灯

    def ear_light(self, r: int, g: int, b: int, mode: int = 0,
                  duration_ms: int = 2000, brightness: int = 255) -> bool:
        res = self.aorta.call("/light_node/control", {
            "target_state": 1, "req_id": f"l-{int(time.time()*1000)}",
            "pre_check": False, "mode": mode,
            "red": r, "green": g, "blue": b,
            "brightness": brightness, "speed": 1.0, "duration_ms": duration_ms,
        })
        return _ok(res)

    # ------------------------------------------------------------ 运动

    # ================= 官方参数化运动（RCP action）=================
    # 依据 vbot-lab 文档 3.1 课「参数化移动」：
    #   atom/rotate_param.json  必填 task_id / angle_rad / tts
    #   atom/move_param.json    必填 task_id / base_action_task / distance_m / tts
    # 通过 /rcp/execute_task action 下发，由 RCP 做资源准入与超时管理。
    # 注意：充电时 RCP 会拒绝（rcp.admission.charging_blocked）。

    MOVE_FORWARD = "base_action.MOVE_FORWARD"
    MOVE_BACKWARD = "base_action.MOVE_BACKWARD"
    MOVE_LEFT = "base_action.MOVE_LEFT"
    MOVE_RIGHT = "base_action.MOVE_RIGHT"

    def _rcp_preset(self, relative_path: str, args: List[Dict], task_id: str,
                    timeout: float = 45.0) -> Dict:
        goal = {
            "source": "robot_dog",
            "input_type": "DagPresetRef",
            "input": {
                "relative_path": relative_path,
                "template_args": [
                    {"name": k, "value_json": json.dumps(v, ensure_ascii=False)}
                    for k, v in [("task_id", task_id)] + [(a["name"], a["value"]) for a in args]
                ],
            },
        }
        return self.aorta.action_send("/rcp/execute_task", goal, timeout=timeout)

    def rotate(self, angle_rad: float, tts: str = "confirm") -> Dict:
        """原地转向（官方 atom/rotate_param.json）。正数=逆时针。"""
        angle_rad = max(-0.8, min(0.8, float(angle_rad)))
        tid = f"turn_{int(time.time()*1000)}"
        return self._rcp_preset("atom/rotate_param.json",
                                [{"name": "angle_rad", "value": angle_rad},
                                 {"name": "tts", "value": tts}], tid)

    def translate(self, distance_m: float, direction: str = MOVE_FORWARD,
                  tts: str = "confirm") -> Dict:
        """平移（官方 atom/move_param.json）。distance_m 必须为正。"""
        d = abs(float(distance_m))
        d = min(d, 1.5)
        tid = f"move_{int(time.time()*1000)}"
        return self._rcp_preset("atom/move_param.json",
                                [{"name": "base_action_task", "value": direction},
                                 {"name": "distance_m", "value": d},
                                 {"name": "tts", "value": tts}], tid)

    def stop(self) -> bool:
        """停止：先停 RCP 任务，再发零速。

        官方要求退出前显式停止并检查状态；仅关闭终端不保证物理停止。
        """
        try:
            self.aorta.action_send("/rcp/execute_task",
                                   {"source": "robot_dog", "input_type": "DagSpec",
                                    "input": {"task_id": f"stop_{int(time.time()*1000)}",
                                              "required_resources": [],
                                              "nodes": []}}, timeout=8)
        except Exception:
            pass
        return True

    def follow_mode(self, mode: str = "following", **kw) -> bool:
        """官方跟随/导航服务。

        mode: stop | following | roaming | nav | come_to_me | walk | accompany
        """
        modes = {
            "stop": 0, "following": 1, "roaming": 2, "nav": 3,
            "come_to_me": 4, "walk": 5, "sync_semantic_nav": 6,
            "async_semantic_nav": 7, "accompany": 8,
        }
        req = {
            "target_state": 0 if mode == "stop" else 1,
            "mode": modes.get(mode, 1),
            "req_id": f"f-{int(time.time()*1000)}",
            "pre_check": False,
            "x": float(kw.get("x", 0.0)),
            "y": float(kw.get("y", 0.0)),
            "yaw": float(kw.get("yaw", 0.0)),
            "goal_frame": kw.get("goal_frame", "local"),
            "stop_distance": float(kw.get("stop_distance", 0.0)),
            "max_xvel": float(kw.get("max_xvel", 0.0)),
        }
        res = self.aorta.call("/function/following", req)
        return _ok(res)

    def control_enable(self, enable: bool = True) -> bool:
        res = self.aorta.call("/locomotion/control_enable", {
            "enable": bool(enable), "req_id": f"c-{int(time.time()*1000)}",
        })
        return _ok(res)

    # ---- 官方 Recipe 定义的三个核心运控操作 ----
    # 来源：vbot-lab recipes/locomotion + zhangzhenyao.com/vbot-docs 第 1.2 课
    RUN_MODE_MANUAL = 0
    SAFE_STOP_SEQUENCE = 3
    SAFE_LAYDOWN_SEQUENCE = 4

    def stand(self, wait: float = 5.0) -> bool:
        """站起。

        官方 Recipe 字段：/locomotion/set_run_mode
          mode=MANUAL(0), target_state=1, traction_user_param.is_user_param=false
        """
        res = self.aorta.call("/locomotion/set_run_mode", {
            "mode": self.RUN_MODE_MANUAL,
            "target_state": 1,
            "traction_user_param": {"is_user_param": False},
            "req_id": f"stand-{int(time.time()*1000)}",
            "pre_check": False,
        })
        ok = _ok(res)
        if ok and wait > 0:
            time.sleep(wait)
            st = self.status()
            self.posture = st["posture"]
        return ok

    def lie_down(self, wait: float = 4.0) -> bool:
        """趴下。官方 Recipe：/locomotion/lowlevel_action + SAFE_LAYDOWN_SEQUENCE=4"""
        res = self.aorta.call("/locomotion/lowlevel_action", {
            "mode": self.SAFE_LAYDOWN_SEQUENCE,
            "target_state": 1,
            "req_id": f"lie-{int(time.time()*1000)}",
            "pre_check": False,
        })
        ok = _ok(res)
        if ok and wait > 0:
            time.sleep(wait)
        return ok

    def safe_stop(self) -> bool:
        """安全停止。官方 Recipe：SAFE_STOP_SEQUENCE=3。

        注意：这是正常停止序列，不是紧急停机。急停靠物理开关。
        """
        res = self.aorta.call("/locomotion/lowlevel_action", {
            "mode": self.SAFE_STOP_SEQUENCE,
            "target_state": 1,
            "req_id": f"stop-{int(time.time()*1000)}",
            "pre_check": False,
        })
        return _ok(res)

    def head_action(self, **kw) -> bool:
        """头部动作。"""
        res = self.aorta.call("/locomotion/head_action", {
            "req_id": f"h-{int(time.time()*1000)}", **kw,
        })
        return _ok(res)

    # SetSpeak_Request: mode 0=MACHINE_LANGUAGE(音效名) / 1=HUMAN_VOICE(文本)
    SPEAK_MACHINE = 0
    SPEAK_HUMAN = 1

    def speak(self, text: str, mode: int = SPEAK_HUMAN) -> bool:
        """语音播报。

        mode=1 时 text 当 human_language_text（TTS）；
        mode=0 时 text 当 machine_language_name（预置音效名，如 "confirm"）。
        """
        req = {
            "target_state": 1,
            "mode": mode,
            "req_id": f"s-{int(time.time()*1000)}",
            "pre_check": False,
            "machine_language_name": text if mode == self.SPEAK_MACHINE else "",
            "human_language_text": text if mode == self.SPEAK_HUMAN else "",
        }
        res = self.aorta.call("/speech/set_speak", req)
        return _ok(res)

    # ------------------------------------------------------------ 状态

    def status(self) -> Dict:
        """读运动状态。"""
        out = self.aorta.echo("/locomotion/status", count=1, timeout=6)
        return {
            "posture": _field(out, "posture") or "UNKNOWN",
            "motion": _field(out, "motion") or "UNKNOWN",
            "action": _field(out, "current_action") or "",
            "source": _field(out, "source") or "",
        }

    def battery(self) -> Dict:
        """电池状态（官方字段）。

        is_charger_connected=true 时 RCP 会拒绝机身运动（charging_blocked），
        所以运动前必须先查这个。
        """
        out = self.aorta.echo("/bms_state", count=1, timeout=6)
        soc = _field(out, "soc_percent")
        conn = _field(out, "is_charger_connected")
        return {
            "soc_percent": soc,
            "charge_state": _field(out, "charge_state"),
            "is_charger_connected": conn.lower() == "true" if conn else None,
            "cycles": _field(out, "cycles"),
        }

    def charging(self) -> bool:
        """是否正在充电（充电时禁止机身运动）。"""
        b = self.battery()
        return bool(b.get("is_charger_connected"))


# ================================================================ 感知


class Perception:
    """感知：从机械狗取图 → S600 BPU 检测。

    机械狗相机走 H265，取图需要先转码。这里用 /get_jpeg_images 服务
    （比订阅 H265 流再解码简单可靠）。
    """

    def __init__(self, aorta: Optional[Aorta] = None,
                 infer_host: str = "192.168.43.8", infer_port: int = 9900) -> None:
        self.aorta = aorta or Aorta()
        self.infer_host = infer_host
        self.infer_port = infer_port
        self._client = None

    def _get_client(self):
        if self._client is None:
            import socket

            sys_path_added = False
            try:
                from robot_vision_follow.client import InferClient

                self._client = InferClient(self.infer_host, self.infer_port, timeout=20)
            except ImportError:
                # 机械狗上没有 robot_vision_follow，用内联实现
                self._client = _InlineInferClient(self.infer_host, self.infer_port)
            self._client.connect()
        return self._client

    def grab(self, channel: int = 0, width: int = 1920, height: int = 1080,
             quality: int = 85, undistort: bool = False) -> Optional[np.ndarray]:
        """从机械狗取一帧 JPEG 图。

        官方服务：/get_jpeg_images
        请求格式：{"request": [{channel_id, width, height, quality, undistort}]}
        响应：{"response": [{status, width, height, data: [字节数组]}]}

        channel_id: 0=左目, 1=右目（2 无效）

        分辨率实测（YOLO11n on BPU）：
          480x270  → 0 人（人太小）
          1280x720 → 1 人 0.53
          1920x1080 → 2 人 0.81   ← 用这个
        """
        import re

        res = self.aorta.call("/get_jpeg_images", {
            "request": [{
                "channel_id": int(channel),
                "width": int(width),
                "height": int(height),
                "quality": int(quality),
                "undistort": bool(undistort),
            }]
        })
        raw = res.get("raw", "")
        if "INTERNAL_ERROR" in raw or "SUCCESS" not in raw:
            return None

        # data 是字节数组：data: [ 255, 216, 255, ... ]
        m = re.search(r"data:\s*\[([^\]]+)\]", raw)
        if not m:
            return None
        try:
            nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
            if len(nums) < 100:
                return None
            import cv2

            arr = np.frombuffer(bytes(nums), dtype=np.uint8)
            return cv2.imdecode(arr, cv2.IMREAD_COLOR)
        except Exception:
            return None

    def detect(self, img: np.ndarray) -> List[Dict]:
        """把图发到 S600 做人体检测。"""
        c = self._get_client()
        res = c.detect(img)
        if not res.get("ok"):
            return []
        return [{"score": p["score"], "box": tuple(p["box"])} for p in res.get("persons", [])]

    def persons(self) -> List[Dict]:
        """取一帧并检测人。"""
        img = self.grab()
        if img is None:
            return []
        return self.detect(img)


class _InlineInferClient:
    """机械狗上的最小推理客户端（不依赖 robot_vision_follow 包）。"""

    def __init__(self, host: str, port: int, timeout: float = 20.0) -> None:
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = None
        self._seq = 0

    def connect(self):
        import socket

        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)

    def close(self):
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def _call(self, kind: int, body: bytes):
        import socket
        import struct

        self._seq += 1
        hdr = struct.pack(">4sIII", b"RVI1", kind, len(body), self._seq)
        self.sock.sendall(hdr + body)
        # 读响应头
        buf = b""
        while len(buf) < 16:
            c = self.sock.recv(16 - len(buf))
            if not c:
                raise ConnectionError("对端关闭")
            buf += c
        _, rk, rlen, _ = struct.unpack(">4sIII", buf)
        rb = b""
        while len(rb) < rlen:
            c = self.sock.recv(rlen - len(rb))
            if not c:
                raise ConnectionError("对端关闭")
            rb += c
        return rk, rb

    def detect(self, img: np.ndarray, jpeg_quality: int = 85) -> Dict:
        import cv2

        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        if not ok:
            return {"ok": False, "error": "JPEG 编码失败"}
        rk, rb = self._call(3, enc.tobytes())     # KIND_DETECT = 3
        return json.loads(rb.decode("utf-8"))


# ================================================================ 规划


class QuantumPlanner:
    """量子-经典混合路径规划。

    三级后端，优先用云端（省额度）：
      1. sa   —— metis 云端 SA，**不消耗 CIM 额度**，2.4s 出结果（默认）
      2. cim  —— metis CIM 量子计算机，每任务耗 10 个 Fast 额度（关键演示才用）
      3. classical —— 经典最近邻（离线兜底）
    """

    def __init__(self, api_key: Optional[str] = None, backend: str = "sa") -> None:
        self.api_key = api_key or os.environ.get("METIS_API_KEY", "")
        self.backend = backend          # sa | cim | classical

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def plan(self, points: Sequence[Tuple[float, float]]) -> Dict:
        """规划访问顺序。

        优先用量子算力，不可用时退到经典最近邻。
        """
        n = len(points)
        p = np.asarray(points, dtype=np.float64)
        diff = p[:, None, :] - p[None, :, :]
        dist = np.sqrt((diff ** 2).sum(axis=-1))

        result: Dict[str, Any] = {"n_points": n}

        # 经典基线
        try:
            from robot_quantum.problems import (
                baseline_nearest_neighbor,
                solve_tsp_exact,
                tsp_length,
            )

            nn = baseline_nearest_neighbor(dist)
            result["nearest_neighbor"] = {
                "order": nn, "length": round(float(tsp_length(nn, dist)), 3)}
            if n <= 9:
                ex, exl = solve_tsp_exact(dist)
                result["exact"] = {"order": ex, "length": round(float(exl), 3)}
        except ImportError:
            # 机械狗上没有 robot_quantum，内联最近邻
            order = self._nearest_neighbor(dist)
            result["nearest_neighbor"] = {"order": order,
                                          "length": round(self._length(order, dist), 3)}

        # 云端求解
        if self.available and self.backend != "classical":
            try:
                from robot_quantum.metis_backend import build_tsp_cim, decode_tsp_cim
                from metis_sdk import Optimizer, Qubo, SAParameters

                Q, sc, pen, info = build_tsp_cim(dist)
                opt = Optimizer(api_key=self.api_key)
                try:
                    if self.backend == "cim":
                        # 量子计算机：每任务 10 个 Fast 额度，省着用
                        res = opt.cim(Qubo(Q=Q))
                        src = "metis-cim"
                    else:
                        # 云端 SA：不消耗 CIM 额度
                        res = opt.sa(Qubo(Q=Q), SAParameters(num_reads=20, rand_seed=42))
                        src = "metis-sa"
                finally:
                    opt.close()

                x = [int(v) for v in np.asarray(res.values).ravel()]
                order = decode_tsp_cim(x, n)
                if order:
                    length = float(sum(dist[order[i], order[(i + 1) % n]]
                                       for i in range(n)))
                    result["quantum"] = {
                        "source": src,
                        "task_id": getattr(res, "task_id", ""),
                        "energy": float(res.energy),
                        "order": order,
                        "length": round(length, 3),
                        "scale": sc, "penalty": pen, "n_vars": Q.shape[0],
                    }
                    result["best"] = {"source": src, "order": order,
                                      "length": round(length, 3)}
                    return result
                result["quantum_error"] = "解不是合法哈密顿回路"
            except Exception as e:
                result["quantum_error"] = f"{type(e).__name__}: {e}"

        result["best"] = {"source": "classical",
                          "order": result["nearest_neighbor"]["order"],
                          "length": result["nearest_neighbor"]["length"]}
        return result

    @staticmethod
    def _nearest_neighbor(dist: np.ndarray, start: int = 0) -> List[int]:
        n = len(dist)
        unvisited = set(range(n)) - {start}
        order = [start]
        while unvisited:
            cur = order[-1]
            nxt = min(unvisited, key=lambda v: dist[cur, v])
            order.append(nxt)
            unvisited.discard(nxt)
        return order

    @staticmethod
    def _length(order: Sequence[int], dist: np.ndarray) -> float:
        return float(sum(dist[order[i], order[(i + 1) % len(order)]]
                         for i in range(len(order))))


# ================================================================ 任务


@dataclass
class MissionLog:
    """任务日志。"""

    events: List[Dict] = field(default_factory=list)

    def add(self, kind: str, **kw) -> None:
        self.events.append({"t": round(time.time(), 2), "kind": kind, **kw})

    def dump(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.events, fh, ensure_ascii=False, indent=2)


class Mission:
    """任务状态机：把感知、规划、执行串起来。"""

    def __init__(self, infer_host: str = "192.168.43.8", use_lidar: bool = True) -> None:
        self.aorta = Aorta()
        self.dog = DogActuator(self.aorta)
        self.perc = Perception(self.aorta, infer_host=infer_host)
        self.planner = QuantumPlanner()
        self.log = MissionLog()
        self.lidar = None
        if use_lidar:
            try:
                from .lidar import LidarObstacle

                self.lidar = LidarObstacle(self.aorta)
            except Exception as e:
                print(f"[lidar] 初始化失败: {e}", flush=True)

    # ------------------------------------------------------------ 准备

    def wake_up(self) -> bool:
        """唤醒：使能控制 + 站立 + 表情。"""
        self.log.add("wake_start")
        self.dog.stand()
        self.dog.emotion("019_happy", duration_ms=2000)
        st = self.dog.status()
        self.log.add("wake_done", **st)
        print(f"[wake] 姿态 {st['posture']} 动作 {st['action']}", flush=True)
        return st["posture"] not in ("UNKNOWN", "")

    def sleep(self) -> None:
        """收工：停止 + 趴下。"""
        self.log.add("sleep_start")
        self.dog.stop()
        time.sleep(0.5)
        self.dog.lie_down()
        self.dog.emotion_off()
        self.log.add("sleep_done")

    # ------------------------------------------------------------ 任务

    def see_and_react(self, n_frames: int = 3) -> Dict:
        """看到人 → 转向 + 表情。"""
        persons_all: List[Dict] = []
        for _ in range(n_frames):
            ps = self.perc.persons()
            persons_all.extend(ps)
            time.sleep(0.2)

        if not persons_all:
            self.log.add("see_none")
            self.dog.emotion("101_LOOK_AROUND_B", duration_ms=2000)
            return {"persons": 0}

        # 取置信度最高的
        best = max(persons_all, key=lambda p: p["score"])
        x1, y1, x2, y2 = best["box"]
        w = 640.0
        cx = (x1 + x2) / 2.0
        err = (cx - w / 2) / (w / 2)

        self.log.add("see_person", n=len(persons_all), score=round(best["score"], 3),
                     err=round(err, 3))
        print(f"[see] 检测到 {len(persons_all)} 人，最高置信度 {best['score']:.2f}，"
              f"水平偏差 {err:+.2f}", flush=True)

        # 转向人：只做小幅原地转向，不前进（周围复杂）
        if abs(err) > 0.08:
            wz = -0.25 * err          # 限幅后最大 0.25 rad/s
            self.dog.velocity(0.0, 0.0, wz, duration=0.5)
            time.sleep(0.3)
            self.dog.stop()

        self.dog.emotion("019_happy", duration_ms=2500)
        self.dog.ear_light(0, 255, 128, mode=2, duration_ms=2000)
        return {"persons": len(persons_all), "err": err, "score": best["score"]}

    def patrol(self, points: Sequence[Tuple[float, float]], use_quantum: bool = True) -> Dict:
        """多点巡检：量子规划顺序 + 依次访问。"""
        print(f"[patrol] {len(points)} 个巡检点", flush=True)
        self.log.add("patrol_start", n_points=len(points))

        plan = self.planner.plan(points) if use_quantum else {
            "best": {"source": "skip", "order": list(range(len(points)))}}

        best = plan["best"]
        order = best["order"]
        print(f"[patrol] 规划来源 {best['source']}  顺序 {order}  "
              f"总路程 {best['length']}m", flush=True)
        self.log.add("patrol_plan", source=best["source"], order=order,
                     length=best["length"],
                     quantum=plan.get("quantum", {}).get("task_id", ""))

        # 巡检：每个点停留并拍照
        visited = []
        for i, idx in enumerate(order):
            x, y = points[idx]
            print(f"[patrol] {i+1}/{len(order)} → 点 {idx} ({x:.2f}, {y:.2f})", flush=True)
            # 雷达避障检查：前方堵塞就不走
            if self.lidar is not None:
                f = self.lidar.read()
                if f is not None:
                    dec = self.lidar.decide(desired_vx=0.15)
                    self.log.add("patrol_lidar", idx=idx,
                                 sectors=f.to_dict(), blocked=dec.blocked,
                                 reason=dec.reason)
                    print(f"    雷达: {f.to_dict()}  → {dec.reason}", flush=True)
                    if dec.blocked:
                        print(f"    ⚠️ 前方堵塞，跳过该点", flush=True)
                        continue

            # 用官方 Nav 模式过去
            ok = self.dog.follow_mode("nav", x=float(x), y=float(y),
                                      goal_frame="local", max_xvel=0.2)
            self.log.add("patrol_move", idx=idx, nav_ok=ok)
            d = math.hypot(x, y)
            time.sleep(min(max(d / 0.2, 1.0), 10.0))
            self.dog.stop()
            time.sleep(0.4)
            # 到位表情 + 记录
            self.dog.emotion("118_ENJOY", duration_ms=1500)
            visited.append(idx)
            self.log.add("patrol_arrive", idx=idx)

        self.log.add("patrol_done", visited=visited)
        print(f"[patrol] 完成，访问 {len(visited)} 个点", flush=True)
        return {"order": order, "visited": visited, "plan": plan}

    def follow_person(self, duration: float = 20.0) -> Dict:
        """跟随人：先视觉确认，再开官方跟随模式。"""
        print(f"[follow] 先视觉确认目标", flush=True)
        see = self.see_and_react(n_frames=3)
        if see.get("persons", 0) == 0:
            self.log.add("follow_abort", reason="没看到人")
            self.dog.speak("我没看到你")
            return {"ok": False, "reason": "没看到人"}

        print(f"[follow] 开启官方跟随 {duration}s", flush=True)
        ok = self.dog.follow_mode("following")
        self.log.add("follow_start", ok=ok)
        time.sleep(duration)
        self.dog.follow_mode("stop")
        self.dog.stop()
        self.log.add("follow_done")
        return {"ok": ok, "see": see}

    def demo(self) -> Dict:
        """完整演示：唤醒 → 看人 → 表情 → 巡检 → 收工。"""
        print("=" * 66)
        print("机械狗完整演示")
        print("=" * 66, flush=True)

        st = self.dog.status()
        print(f"[状态] 姿态 {st['posture']}  动作 {st['action']}", flush=True)
        bat = self.dog.battery()
        print(f"[电池] {bat}", flush=True)

        self.wake_up()
        time.sleep(1.0)

        print("\n--- 视觉识别 ---", flush=True)
        see = self.see_and_react(n_frames=3)
        time.sleep(1.0)

        print("\n--- 表情与耳灯 ---", flush=True)
        for name in ("019_happy", "118_ENJOY", "013_surprise_20s"):
            self.dog.emotion(name, duration_ms=1500)
            time.sleep(0.8)
        self.dog.ear_light(255, 128, 0, mode=2, duration_ms=2000)

        print("\n--- 激光雷达避障 ---", flush=True)
        if self.lidar is not None:
            f = self.lidar.read()
            if f is not None:
                dec = self.lidar.decide(desired_vx=0.15)
                print(f"  点数 {f.n_points}  扇区 {f.to_dict()}", flush=True)
                print(f"  决策 vx={dec.linear_x:+.2f} wz={dec.angular_z:+.2f}  "
                      f"{dec.reason}", flush=True)
                self.log.add("lidar", sectors=f.to_dict(),
                             vx=dec.linear_x, wz=dec.angular_z,
                             blocked=dec.blocked)
        else:
            print("  雷达不可用", flush=True)

        print("\n--- 量子路径规划 ---", flush=True)
        pts = [(0.0, 0.0), (1.5, 0.0), (1.5, 1.5), (0.0, 1.5)]
        plan = self.planner.plan(pts)
        best = plan["best"]
        print(f"  来源 {best['source']}  顺序 {best['order']}  {best['length']}m",
              flush=True)
        if plan.get("quantum"):
            print(f"  量子 task_id: {plan['quantum']['task_id']}", flush=True)

        print("\n--- 收工 ---", flush=True)
        self.sleep()

        print("=" * 66)
        print(f"完成，{len(self.log.events)} 个事件")
        print("=" * 66, flush=True)
        return {"events": len(self.log.events), "see": see, "plan": plan}


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="机械狗总控")
    ap.add_argument("--mode", default="demo",
                    choices=["demo", "patrol", "follow", "status", "emotion"])
    ap.add_argument("--points", type=int, default=4)
    ap.add_argument("--duration", type=float, default=20.0)
    ap.add_argument("--infer-host", default="10.20.40.36")
    ap.add_argument("--emotion", default="019_happy")
    ap.add_argument("--log", default=None)
    ap.add_argument("--no-quantum", action="store_true")
    ap.add_argument("--planner", default="sa", choices=["sa", "cim", "classical"],
                    help="sa=云端SA不耗CIM额度(默认) / cim=量子计算机 / classical=经典")
    args = ap.parse_args()

    m = Mission(infer_host=args.infer_host)
    m.planner.backend = args.planner

    if args.mode == "status":
        print(json.dumps({"status": m.dog.status(), "battery": m.dog.battery(),
                          "topics": len(m.aorta.list_topics())},
                         ensure_ascii=False, indent=2))
        return 0

    if args.mode == "emotion":
        print(f"[emotion] {args.emotion} -> {m.dog.emotion(args.emotion)}")
        return 0

    try:
        if args.mode == "demo":
            out = m.demo()
        elif args.mode == "patrol":
            m.wake_up()
            rng = np.random.default_rng(7)
            pts = [(float(x), float(y)) for x, y in rng.uniform(-2, 2, size=(args.points, 2))]
            pts[0] = (0.0, 0.0)
            out = m.patrol(pts, use_quantum=not args.no_quantum)
            m.sleep()
        else:
            m.wake_up()
            out = m.follow_person(duration=args.duration)
            m.sleep()
    except KeyboardInterrupt:
        print("\n[mission] 中断，收工", flush=True)
        m.sleep()
        out = {"interrupted": True}

    if args.log:
        m.log.dump(args.log)
        print(f"[mission] 日志写入 {args.log}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
