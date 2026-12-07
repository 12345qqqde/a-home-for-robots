"""Vbot 机器狗控制 SDK —— 直接暴露给 GPT-6.1-sol 的全部能力。

只依赖标准库 + rclpy + numpy，不依赖 roborsi 内部实现，可单独部署到设备。
所有安全限位都在这里（RoboRSI 要求：安全放 Env/skill，不放 prompt）。

SDK 面（对应 RoboRSI 的 base skills）：
    look()        雷达 5 扇区 + 视觉人数          → 感知
    get_pose()    里程计位姿 + 姿态 + 电量+充电态  → 状态
    move()        闭环平移，行进中实时避障         → 运动
    turn()        闭环转角，侧向安全门              → 运动
    stop()        归零                              → 运动
    stand/lie()   站起 / 趴下                       → 姿态
    speak()       语音                              → 交互
    emotion()     表情                              → 交互

设备事实（来自 vbot-lab 官方文档 + 现场实测）：
  * aorta topic 无 pub 子命令，指令只能 aorta action send / 服务调用
  * /vel_cmd 由 aorta_ros2_bridge 订阅，QoS 必须 MANUAL_BY_TOPIC + 250ms 租约 + 100ms deadline
  * 速度是流式契约，单发不动，必须 >=10Hz 连续发布，退出显式归零
  * 充电中（is_charger_connected=true）RCP 拒绝机身运动
  * 雷达 16 线 5Hz，point_stride=26，自身遮挡在 0.3m 附近（抬头看雷达）
"""
from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
import threading
import time
from typing import Dict, List, Optional, Tuple

import numpy as np

# ==================== 安全限位（硬编码，不接受 prompt 覆盖）====================
MAX_STEP_M = 0.30          # 单步最大位移
START_GAP_M = 1.00         # 起步前正前方最小余量
HARD_STOP_M = 0.45         # 行进中前方低于此值紧急停车
MAX_VX = 0.15              # m/s
MAX_WZ = 0.45              # rad/s
RATE_HZ = 20.0
ENV_SCRIPT = "/tmp/dog_env.sh"
OBS_MIN_RANGE = 0.15       # 雷达最小可信距离（规格 0.2，留余量）
# 自身遮挡靠"角度+距离"判定，不能用全局最小距离——
# 否则 0.45m 内的真实障碍会被当成无障碍（危险）
SELF_MAX_DIST = 0.70       # 这个范围内
SELF_REAR_DEG = 110.0      # 且落在后方 ±110° 之外，判为机身自遮挡


def _sh(cmd: str, timeout: float = 20.0) -> Tuple[int, str, str]:
    full = f"source {shlex.quote(ENV_SCRIPT)} >/dev/null 2>&1; {cmd}"
    try:
        r = subprocess.run(["bash", "-lc", full], capture_output=True,
                           text=True, timeout=timeout)
        return r.returncode, r.stdout or "", r.stderr or ""
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def _field(text: str, key: str) -> str:
    m = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", text, re.MULTILINE)
    if not m:
        return ""
    return m.group(1).strip().rstrip(",").strip('"\'')


def _block_num(text: str, block: str, key: str) -> Optional[float]:
    m = re.search(rf"{block}:\s*\{{[^}}]*?{key}:\s*(-?[\d.eE+-]+)", text, re.S)
    return float(m.group(1)) if m else None


# ==================== 激光雷达 ====================
SECTORS = ("far_left", "left", "center", "right", "far_right")
_BOUNDS = (-180, -45, -15, 15, 45, 180)
_POINT_DTYPE = np.dtype([
    ("x", "<f4"), ("y", "<f4"), ("z", "<f4"),
    ("intensity", "<f4"), ("ring", "<u2"), ("timestamp", "<f8"),
])
POINT_STRIDE = 26


class Lidar:
    """雷达 5 扇区感知。"""

    def read(self, timeout: float = 12.0) -> Optional[Dict[str, Optional[float]]]:
        code, out, _ = _sh(f"timeout {int(timeout)} aorta topic echo "
                           f"/lidar_points --count 1", timeout=timeout + 4)
        if not out:
            return None
        m = re.search(r"data:\s*\[([^\]]+)\]", out, re.S)
        if not m:
            return None
        try:
            nums = np.array([int(v) for v in re.findall(r"\d+", m.group(1))], dtype=np.uint8)
        except (ValueError, OverflowError):
            return None
        n = len(nums) // POINT_STRIDE
        if n == 0:
            return None
        arr = np.frombuffer(nums.tobytes()[: n * POINT_STRIDE], dtype=_POINT_DTYPE)
        x, y, z = arr["x"], arr["y"], arr["z"]
        ok = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
        if not ok.any():
            return None
        x, y, z = x[ok], y[ok], z[ok]
        dist = np.sqrt(x ** 2 + y ** 2)
        ang = np.degrees(np.arctan2(y, x))
        absang = np.abs(ang)
        self_occ = (dist < SELF_MAX_DIST) & (absang > SELF_REAR_DEG)
        valid = ((dist >= OBS_MIN_RANGE) & (dist <= 20.0)
                 & (z >= -0.3) & (z <= 1.2) & (~self_occ))
        out_d: Dict[str, Optional[float]] = {}
        for i, name in enumerate(SECTORS):
            lo, hi = _BOUNDS[i], _BOUNDS[i + 1]
            mm = valid & (ang >= lo) & (ang < hi)
            out_d[name] = round(float(dist[mm].min()), 2) if mm.any() else None
        out_d["n_points"] = int(valid.sum())
        return out_d


# ==================== 速度驱动（官方 /vel_cmd）====================
def _qos_profile():
    from rclpy.duration import Duration
    from rclpy.qos import (DurabilityPolicy, LivelinessPolicy, QoSProfile,
                           ReliabilityPolicy)

    qos = QoSProfile(depth=10)
    qos.reliability = ReliabilityPolicy.RELIABLE
    qos.durability = DurabilityPolicy.VOLATILE
    qos.liveliness = LivelinessPolicy.MANUAL_BY_TOPIC
    qos.liveliness_lease_duration = Duration(nanoseconds=250_000_000)
    qos.deadline = Duration(nanoseconds=100_000_000)
    return qos


class Velocity:
    """后台线程 20Hz 发布 Twist，满足 bridge 的 deadline/租约。"""

    def __init__(self) -> None:
        self._inited = False
        self._node = None
        self._pub = None
        self._thread: Optional[threading.Thread] = None
        self._evt: Optional[threading.Event] = None
        self._cur = (0.0, 0.0, 0.0)

    def _ensure(self) -> bool:
        if self._inited:
            return True
        try:
            import rclpy
            from geometry_msgs.msg import Twist
            from rclpy.node import Node

            if not rclpy.ok():
                rclpy.init(args=None)
            self._node = Node("vbot_sdk_velocity")
            self._pub = self._node.create_publisher(Twist, "/vel_cmd", _qos_profile())
            self._inited = True
            return True
        except Exception as e:
            print(f"[sdk.velocity] init failed: {e}")
            return False

    @staticmethod
    def _twist(vx: float, vy: float, wz: float):
        from geometry_msgs.msg import Twist

        m = Twist()
        m.linear.x = float(vx)
        m.linear.y = float(vy)
        m.angular.z = float(wz)
        return m

    def start(self, vx: float = 0.0, vy: float = 0.0, wz: float = 0.0) -> bool:
        if not self._ensure():
            return False
        self._cur = (max(-MAX_VX, min(MAX_VX, vx)),
                     max(-MAX_VX, min(MAX_VX, vy)),
                     max(-MAX_WZ, min(MAX_WZ, wz)))
        if self._thread and self._thread.is_alive():
            return True
        self._evt = threading.Event()

        def loop():
            period = 1.0 / RATE_HZ
            while not self._evt.is_set():
                try:
                    self._pub.publish(self._twist(*self._cur))
                    self._pub.assert_liveliness()
                except Exception:
                    break
                time.sleep(period)

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()
        return True

    def update(self, vx: Optional[float] = None, vy: Optional[float] = None,
               wz: Optional[float] = None) -> None:
        cx, cy, cz = self._cur
        self._cur = (
            cx if vx is None else max(-MAX_VX, min(MAX_VX, vx)),
            cy if vy is None else max(-MAX_VX, min(MAX_VX, vy)),
            cz if wz is None else max(-MAX_WZ, min(MAX_WZ, wz)),
        )

    def halt(self, settle: float = 0.3) -> None:
        if self._evt:
            self._evt.set()
        if self._thread:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._inited:
            self._cur = (0.0, 0.0, 0.0)
            zero = self._twist(0.0, 0.0, 0.0)
            for _ in range(5):
                try:
                    self._pub.publish(zero)
                except Exception:
                    break
                time.sleep(0.02)
        time.sleep(settle)

    def close(self) -> None:
        self.halt(settle=0.2)
        if self._inited:
            try:
                self._node.destroy_node()
                import rclpy

                if rclpy.ok():
                    rclpy.shutdown()
            except Exception:
                pass
            self._inited = False


# ==================== Vbot SDK 主体 ====================
class VbotSDK:
    """机器狗控制 SDK（Thread-safe 用法：单实例，串行调用）。"""

    def __init__(self) -> None:
        self.lidar = Lidar()
        self.vel = Velocity()
        self._lock = threading.Lock()

    # ---------------- 低层调用 ----------------
    def call(self, service: str, body: Dict, timeout: float = 15.0) -> Dict:
        cmd = (f"timeout {int(timeout)} aorta service call {shlex.quote(service)} "
               f"{shlex.quote(json.dumps(body, ensure_ascii=False))}")
        code, out, err = _sh(cmd, timeout=timeout + 4)
        return {"code": code, "status": _field(out, "status"),
                "success": _field(out, "success"),
                "message": _field(out, "message"),
                "raw": out.strip(), "stderr": err.strip()}

    def action(self, action: str, goal: Dict, timeout: float = 40.0) -> Dict:
        import tempfile

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as fh:
            json.dump(goal, fh, ensure_ascii=False)
            path = fh.name
        try:
            code, out, err = _sh(
                f"timeout {int(timeout)} aorta action send --non-blocking "
                f"--json @{path} {shlex.quote(action)}", timeout=timeout + 4)
            gid = _field(out, "Goal ID")
            gsec = _field(out, "Goal Secret")
            term = {}
            if gid and gsec:
                _, wout, werr = _sh(
                    f"timeout {int(timeout)} aorta action wait "
                    f"--goal-id {shlex.quote(gid)} --goal-secret {shlex.quote(gsec)} "
                    f"--timeout {int(timeout)} {shlex.quote(action)}", timeout=timeout + 4)
                term = {"status": _field(wout, "Status"), "raw": wout.strip(),
                        "error": self._err(wout)}
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return {"ok": (term.get("status") or "").upper() == "SUCCEEDED",
                "status": term.get("status") or _field(out, "Status"),
                "error": term.get("error") or {}, "raw": term.get("raw", "")}

    @staticmethod
    def _err(text: str) -> Dict:
        m = re.search(r"Message:\s*(\{)", text)
        if not m:
            return {}
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[m.start(1):])
            return obj if isinstance(obj, dict) else {}
        except json.JSONDecodeError:
            return {}

    # ---------------- 状态 ----------------
    def get_pose(self) -> Dict:
        """里程计 + 姿态 + 电量。"""
        _, odo, _ = _sh("timeout 8 aorta topic echo /odometry --count 1", timeout=12)
        x = _block_num(odo, "pose_position", "x")
        y = _block_num(odo, "pose_position", "y")
        qz = _block_num(odo, "pose_orientation", "z")
        qw = _block_num(odo, "pose_orientation", "w")
        yaw = 2.0 * math.atan2(qz, qw) if (qz is not None and qw is not None) else None

        _, st, _ = _sh("timeout 8 aorta topic echo /locomotion/status --count 1", timeout=12)
        _, bms, _ = _sh("timeout 8 aorta topic echo /bms_state --count 1", timeout=12)
        conn = _field(bms, "is_charger_connected").lower() == "true"

        return {
            "odom": {"x": round(x, 3) if x is not None else None,
                     "y": round(y, 3) if y is not None else None,
                     "yaw": round(yaw, 3) if yaw is not None else None},
            "posture": _field(st, "posture") or "UNKNOWN",
            "motion": _field(st, "motion") or "UNKNOWN",
            "action": _field(st, "current_action"),
            "soc_percent": _field(bms, "soc_percent"),
            "charging": conn,
        }

    def look(self) -> Dict:
        """雷达 5 扇区 + 视觉人数。"""
        sectors = self.lidar.read()
        persons = 0
        score = 0.0
        try:
            img = self.camera_jpeg()
            if img is not None:
                persons, score = self.detect_persons(img)
        except Exception:
            pass
        return {"sectors": sectors, "persons": persons, "person_score": round(score, 3)}

    # ---------------- 相机 ----------------
    def camera_jpeg(self, channel: int = 0, width: int = 1280,
                    height: int = 720, quality: int = 82):
        """官方 /get_jpeg_images（data 是字节数组）。"""
        body = {"request": [{"channel_id": int(channel), "width": int(width),
                             "height": int(height), "quality": int(quality),
                             "undistort": False}]}
        res = self.call("/get_jpeg_images", body, timeout=15)
        raw = res.get("raw", "")
        if "SUCCESS" not in raw:
            return None
        m = re.search(r"data:\s*\[([^\]]+)\]", raw)
        if not m:
            return None
        try:
            import cv2

            nums = np.array([int(v) for v in re.findall(r"\d+", m.group(1))],
                            dtype=np.uint8)
            if nums.size < 100:
                return None
            return cv2.imdecode(np.frombuffer(nums.tobytes(), dtype=np.uint8),
                                cv2.IMREAD_COLOR)
        except Exception:
            return None

    def detect_persons(self, img, host: str = "192.168.43.8",
                       port: int = 9900) -> Tuple[int, float]:
        """送到 S600 BPU 做人体检测。"""
        import socket
        import struct

        import cv2

        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return 0, 0.0
        try:
            s = socket.create_connection((host, port), timeout=15)
            s.settimeout(20)
            hdr = struct.pack(">4sIII", b"RVI1", 3, len(enc.tobytes()), 1)
            s.sendall(hdr + enc.tobytes())
            buf = b""
            while len(buf) < 16:
                c = s.recv(16 - len(buf))
                if not c:
                    return 0, 0.0
                buf += c
            _, _, rlen, _ = struct.unpack(">4sIII", buf)
            body = b""
            while len(rb := rlen - len(body)) > 0:
                c = s.recv(rb)
                if not c:
                    break
                body += c
            s.close()
            d = json.loads(body.decode("utf-8"))
            ps = d.get("persons", [])
            return len(ps), max((p["score"] for p in ps), default=0.0)
        except Exception:
            return 0, 0.0

    # ---------------- 运动 ----------------
    # ---------------- 运动：交给机械狗自身导航栈 ----------------
    # 依据现场实测：/function/following mode=3(NAV_TO_POINT) 会让机械狗
    # 用自己的 SLAM + 规划器走过去，0.3m 目标 2 秒到位（实测位移 0.324m）。
    # 所以这里只下发目标点，不手搓速度环 —— 这才是"按机械狗的逻辑"。

    FOLLOW_STOP = 0
    FOLLOW_NAV = 3

    def _following(self, body: Dict, timeout: float = 40.0) -> Dict:
        res = self.call("/function/following", body, timeout=timeout)
        st = res.get("status") or res.get("success")
        return {"ok": st == "SUCCESS" or st == "true",
                "status": st, "message": res.get("message", ""),
                "raw": res.get("raw", "")}

    def navigate(self, dx: float, dy: float = 0.0, yaw: float = 0.0,
                 max_xvel: float = 0.12, stop_distance: float = 0.15) -> Dict:
        """让机械狗自己导航到相对目标点（local 帧），它自行避障。

        单次位移硬限 MAX_STEP_M，速度硬限 max_xvel。
        返回后用里程计核对真实位移。
        """
        with self._lock:
            st = self.get_pose()
            if st.get("charging"):
                return {"ok": False, "reason": "charging_blocked"}

            f0 = self.lidar.read(timeout=10)
            if not f0:
                return {"ok": False, "reason": "lidar_unavailable"}
            front = f0.get("center")
            if front is not None and front < HARD_STOP_M:
                return {"ok": False, "reason": "insufficient_clearance",
                        "front_m": front,
                        "detail": f"正前方 {front:.2f}m < {HARD_STOP_M}m"}

            # 目标夹到安全范围
            scale = 1.0
            dist = math.hypot(dx, dy)
            if dist > MAX_STEP_M:
                scale = MAX_STEP_M / dist
            gx, gy = dx * scale, dy * scale

            p0 = st["odom"]
            r = self._following({
                "target_state": 1, "mode": self.FOLLOW_NAV,
                "req_id": f"nav-{int(time.time()*1000)}",
                "pre_check": False,
                "x": round(gx, 3), "y": round(gy, 3), "yaw": float(yaw),
                "goal_frame": "local",
                "stop_distance": float(stop_distance),
                "max_xvel": min(float(max_xvel), MAX_VX),
            })
            if not r["ok"]:
                return {"ok": False, "reason": "nav_rejected",
                        "status": r.get("status"), "message": r.get("message", "")[:120]}

            # 等它走完（位移或超时），期间监控雷达，危险则立刻停
            t0 = time.perf_counter()
            moved = 0.0
            stop_reason = ""
            try:
                while time.perf_counter() - t0 < 20.0:
                    time.sleep(0.25)
                    fl = self.lidar.read(timeout=6)
                    if fl and (fl.get("center") or 9.9) < HARD_STOP_M * 0.85:
                        stop_reason = f"emergency_stop: front {fl['center']}m"
                        self._following({"target_state": 0, "mode": self.FOLLOW_STOP,
                                         "req_id": f"stop-{int(time.time()*1000)}",
                                         "pre_check": False})
                        break
                    cur = self.get_pose()["odom"]
                    if p0.get("x") is not None and cur.get("x") is not None:
                        moved = math.hypot(cur["x"] - p0["x"], cur["y"] - p0["y"])
                        if moved >= math.hypot(gx, gy) - 0.08:
                            break
            finally:
                self._following({"target_state": 0, "mode": self.FOLLOW_STOP,
                                 "req_id": f"stop-{int(time.time()*1000)}",
                                 "pre_check": False})

            f1 = self.lidar.read(timeout=8)
            return {"ok": moved >= math.hypot(gx, gy) - 0.12 and not stop_reason,
                    "moved_m": round(moved, 3),
                    "target_m": round(math.hypot(gx, gy), 3),
                    "sectors_after": f1,
                    "pose_after": self.get_pose()["odom"],
                    "reason": stop_reason or None}

    def turn(self, angle_rad: float) -> Dict:
        """原地转向：同样走机械狗自身导航（目标点=当前位置，只给 yaw）。"""
        with self._lock:
            st = self.get_pose()
            if st.get("charging"):
                return {"ok": False, "reason": "charging_blocked"}
            f = self.lidar.read(timeout=8)
            if f:
                near = min([v for v in f.values() if isinstance(v, (int, float))],
                           default=9.9)
                if near < 0.30:
                    return {"ok": False, "reason": "insufficient_space",
                            "nearest_m": near}

            y0 = st["odom"].get("yaw")
            if y0 is None:
                return {"ok": False, "reason": "odometry_unavailable"}

            ang = max(-1.2, min(1.2, float(angle_rad)))
            target_yaw = (y0 + ang + math.pi) % (2 * math.pi) - math.pi
            r = self._following({
                "target_state": 1, "mode": self.FOLLOW_NAV,
                "req_id": f"turn-{int(time.time()*1000)}",
                "pre_check": False,
                "x": 0.0, "y": 0.0, "yaw": float(target_yaw),
                "goal_frame": "local", "stop_distance": 0.05,
                "max_xvel": 0.05,
            })
            t0 = time.perf_counter()
            turned = 0.0
            try:
                while time.perf_counter() - t0 < 12.0:
                    time.sleep(0.25)
                    cur = self.get_pose()["odom"]
                    if cur.get("yaw") is not None:
                        d = cur["yaw"] - y0
                        turned = (d + math.pi) % (2 * math.pi) - math.pi
                        if abs(turned) >= abs(ang) - 0.10:
                            break
            finally:
                self._following({"target_state": 0, "mode": self.FOLLOW_STOP,
                                 "req_id": f"stop-{int(time.time()*1000)}",
                                 "pre_check": False})
            return {"ok": abs(turned) >= abs(ang) - 0.15,
                    "turned_rad": round(turned, 3), "target_rad": round(ang, 3),
                    "nav_ok": r["ok"]}

    def stop(self) -> Dict:
        self.vel.halt(settle=0.2)
        return {"ok": True}

    # ---------------- 姿态 ----------------
    def stand(self) -> Dict:
        r = self.call("/locomotion/set_run_mode", {
            "mode": 0, "target_state": 1,
            "traction_user_param": {"is_user_param": False},
            "req_id": f"stand-{int(time.time()*1000)}", "pre_check": False})
        time.sleep(4.0)
        return {"ok": r.get("status") == "SUCCESS",
                "posture": self.get_pose().get("posture")}

    def lie_down(self) -> Dict:
        r = self.call("/locomotion/lowlevel_action", {
            "mode": 4, "target_state": 1,
            "req_id": f"lie-{int(time.time()*1000)}", "pre_check": False})
        time.sleep(3.5)
        return {"ok": r.get("status") == "SUCCESS",
                "posture": self.get_pose().get("posture")}

    # ---------------- 交互 ----------------
    def speak(self, text: str, mode: int = 1) -> Dict:
        r = self.call("/speech/set_speak", {
            "target_state": 1, "mode": mode,
            "req_id": f"spk-{int(time.time()*1000)}", "pre_check": False,
            "machine_language_name": text if mode == 0 else "",
            "human_language_text": text if mode == 1 else ""})
        return {"ok": r.get("status") == "SUCCESS" or r.get("success") == "true"}

    def emotion(self, emotion_id: int, duration_ms: int = 2500) -> Dict:
        r = self.call("/display_node/play_emotion", {
            "target_state": 1, "mode": int(emotion_id), "duration_ms": int(duration_ms),
            "req_id": f"emo-{int(time.time()*1000)}", "pre_check": False})
        return {"ok": r.get("status") == "SUCCESS" or r.get("success") == "true"}

    def ear_light(self, r: int = 0, g: int = 255, b: int = 128,
                  mode: int = 2, duration_ms: int = 2000) -> Dict:
        res = self.call("/light_node/control", {
            "target_state": 1, "mode": int(mode), "red": int(r), "green": int(g),
            "blue": int(b), "brightness": 255, "speed": 1.0,
            "duration_ms": int(duration_ms),
            "req_id": f"lt-{int(time.time()*1000)}", "pre_check": False})
        return {"ok": res.get("status") == "SUCCESS" or res.get("success") == "true"}

    def close(self) -> None:
        self.vel.close()
