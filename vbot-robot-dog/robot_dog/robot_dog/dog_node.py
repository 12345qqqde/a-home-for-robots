#!/usr/bin/env python3
"""dog_node.py —— 机器狗常驻数据节点（替代 dog_collector.py 的轮询架构）

为什么重写：
    旧 collector 每采一轮就 spawn 6 个 `aorta topic echo --count 1`，
    每个都重建 Zenoh 会话 + 拉 schema。实测泄漏 405 个残留进程、
    线程 6776 / 上限 8704 → sshd fork 不出子进程 → 整机失联、只能物理重启。

这一版的原则：
    1) 数据面 = 常驻流。每个话题**一个长生命周期进程**，持续读 stdout，
       稳态零 spawn。进程数固定（7 个流 + 1 个图像请求），不随时间增长。
    2) 任何子进程超时/退出，一律 killpg 整组，绝不只杀 shell。
    3) 动作面 = 单 worker 队列，并发硬上限 1，超时 killpg。
    4) 自带看门狗：线程/子进程数超阈值就主动退出让守护拉起，
       赶在整机资源耗尽之前自救，而不是把整机拖死。
    5) 状态落盘 /userdata/vbot（持久），不放 /tmp（重启即丢）。

HTTP 接口与旧 collector 完全兼容，dog_patrol.py / 大屏无需改动。
新增 /api/health 暴露每个源的新鲜度、重启次数、线程数，便于监控与验收。
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

AORTA = os.environ.get("AORTA_BIN", "/opt/vita/aorta/bin/aorta")
VEL = None          # 常驻 /vel_cmd 发布器，首次 POST /api/vel 时建
AUTO = None         # 狗身上的自主核心：L0 反射 20Hz + L1 探索 5Hz
VEL_DEADMAN_S = 0.6   # 失联超过这个时间 -> 自动零速（防控制端崩了狗一直走）
VEL_MIN_CLEAR = 0.50  # 正前方净空下限，低于它强制不许前进


def _auto():
    """懒建自主核心。L0/L1 都直读进程内 SH['lidar']，不发 HTTP 不起进程。"""
    global AUTO
    if AUTO is None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from autonomy_core import Autonomy
        AUTO = Autonomy(SH, lambda: VEL, log=log)
    return AUTO


def _ensure_vel():
    global VEL
    if VEL is None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from velocity import VelocityDriver
        VEL = VelocityDriver()
    return VEL
# action wait / cancel 都要求末尾带位置参数 <ACTION>，漏了会 0.3s 报 usage 错误
ACTION_NAME = "/rcp/execute_task"
PORT = int(os.environ.get("DOG_NODE_PORT", "8766"))
HOME = os.environ.get("DOG_NODE_HOME", "/userdata/vbot/robot_dog")

ENV = dict(os.environ)
ENV["PATH"] = "/opt/vita/aorta/bin:" + ENV.get("PATH", "")
# 官方 EDU 会话配置——缺这行 aorta 会被访问控制拒绝
ENV["ZENOH_SESSION_CONFIG_URI"] = "/opt/vita/aorta/edu/edu_session.json5"
# aorta CLI 子进程必须用 zenoh；父进程（rclpy）用 fastrtps，两者互不干扰
ENV["RMW_IMPLEMENTATION"] = "rmw_zenoh_cpp"
ENV["ROS_DOMAIN_ID"] = "178"
ENV["ROS_LOCALHOST_ONLY"] = "1"

# stdbuf 强制行缓冲：管道下 aorta 可能块缓冲，导致数据延迟数秒
STDBUF = shutil.which("stdbuf")

# 测试用：AORTA_PREFIX='["python","/path/fake_aorta.py"]' 可在没有狗时替身验证
AORTA_PREFIX = json.loads(os.environ.get("AORTA_PREFIX", "null"))


def aorta_argv(*args):
    if AORTA_PREFIX:
        return list(AORTA_PREFIX) + list(args)
    return [AORTA] + list(args)


SH = {
    "lock": threading.RLock(),
    "pose": None, "lidar": [], "lidar_meta": {},
    "locomotion": {}, "bms": {}, "sm": {}, "servo": {},
    "detections": [], "left": b"", "right": b"", "cam_meta": {},
    "errors": {}, "hz": {}, "t": 0.0,
    # 每个数据源最后一次真正更新的时刻 —— 避障必须用它判新鲜度，
    # 否则流一断，lidar 就永远停在最后一帧，狗会照着几秒前的世界走路。
    "ts": {},
    # 真撞检测（2026-12-07，用户指令：扭矩/冲击才算真撞）：
    # imu 单位 g（静息 |a|≈1.02，步态瞬峰实测 1.47）；bms_cur_hist 是
    # |电流| 滚动窗口（放电方向会翻符号，一律取绝对值）。
    "imu": {}, "imu_hist": [], "bms_cur_hist": [],
}


def stamp(key):
    """在持有 SH['lock'] 的临界区里调用。"""
    SH["ts"][key] = time.time()

STOP = threading.Event()
CHILDREN: dict[int, subprocess.Popen] = {}
CHILD_LOCK = threading.Lock()


def log(msg):
    print(f"[dog_node {time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------- 子进程：统一 killpg ----------------
def spawn(argv, merge_stderr=True):
    """起一个子进程并登记。start_new_session 保证能整组杀掉。"""
    if STDBUF:
        argv = [STDBUF, "-oL", "-eL"] + argv
    p = subprocess.Popen(
        argv, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT if merge_stderr else subprocess.PIPE,
        text=True, bufsize=1, env=ENV, start_new_session=True)
    with CHILD_LOCK:
        CHILDREN[p.pid] = p
    return p


def killpg(p):
    """杀整个进程组。只杀 shell 会留下 aorta 僵尸——这是上次整机打满的根因。"""
    if p is None:
        return
    try:
        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception:
        try:
            p.kill()
        except Exception:
            pass
    try:
        p.wait(timeout=3)
    except Exception:
        pass
    with CHILD_LOCK:
        CHILDREN.pop(p.pid, None)


def run_once(argv, timeout=12):
    """一次性请求（图像/服务调用/动作）。超时必 killpg。

    必须合并 stderr：aorta 把 `Status: SUCCEEDED` / `--goal-id` 这类人读行
    打到 **stderr**，JSON 才在 stdout。分开收会让 wait 永远解析不到终态，
    每个动作 0.3s 就被判 PENDING 并取消——狗于是原地不动。
    """
    try:
        p = spawn(argv, merge_stderr=True)
    except Exception as e:
        return "", -1, str(e)
    try:
        out, _ = p.communicate(timeout=timeout)
        rc = p.returncode
        with CHILD_LOCK:
            CHILDREN.pop(p.pid, None)
        return out or "", rc, ""
    except subprocess.TimeoutExpired:
        killpg(p)
        return "", -1, "timeout(killed)"
    except Exception as e:
        killpg(p)
        return "", -1, str(e)


# ---------------- 官方 CLI 文本解析（沿用已验证的实现） ----------------
def parse_data_array(text, key="data"):
    i = text.find(key + ": [")
    if i < 0:
        return b""
    i = text.index("[", i) + 1
    depth, j = 1, i
    while j < len(text) and depth:
        c = text[j]
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
        j += 1
    return bytes(int(x) for x in re.findall(r"\d+", text[i:j - 1]))


def parse_block(text, name):
    m = re.search(re.escape(name) + r":\s*\{([^}]*)\}", text, re.S)
    if not m:
        return {}
    out = {}
    for k, v in re.findall(r"(\w+):\s*(-?[\d.eE+-]+)", m.group(1)):
        try:
            out[k] = float(v)
        except ValueError:
            pass
    return out


def parse_str(text, key):
    m = re.search(re.escape(key) + r':\s*"?([\w/\.\-]+)"?', text)
    return m.group(1) if m else None


def parse_num(text, key):
    m = re.search(re.escape(key) + r":\s*(-?[\d.eE+-]+)", text)
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


def parse_bool(text, key):
    m = re.search(re.escape(key) + r":\s*(true|false)", text)
    return None if not m else (m.group(1) == "true")


MSG_MARK = re.compile(r"-{2,}\s*Message\s+\d+\s*-{2,}")


# ---------------- 常驻流 ----------------
class Stream:
    """一个话题 = 一个长生命周期 aorta echo 进程 + 一个读线程。

    稳态零 spawn：进程只在死掉时重启（带退避），不随采集轮次增长。
    """

    def __init__(self, name, topic, on_block, stale=6.0):
        self.name, self.topic = name, topic
        self.on_block, self.stale = on_block, stale
        self.p = None
        self.msgs = 0
        self.restarts = 0
        self.last_t = 0.0
        self.buf = ""
        self.saw_mark = False
        self.last_flush = time.time()
        self.thread = threading.Thread(target=self._run, name=f"stream-{name}",
                                       daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        backoff = 1.0
        while not STOP.is_set():
            try:
                self.p = spawn(aorta_argv("topic", "echo", self.topic))
                log(f"stream {self.name} up pid={self.p.pid}")
                self.buf = ""
                for line in self.p.stdout:
                    if STOP.is_set():
                        break
                    self.buf += line
                    self._drain()
                rc = self.p.wait()
                log(f"stream {self.name} exited rc={rc}")
            except Exception as e:
                log(f"stream {self.name} error {type(e).__name__}: {e}")
            finally:
                killpg(self.p)
                self.p = None
            if STOP.is_set():
                break
            with SH["lock"]:
                SH["errors"][self.name] = f"stream down, retry in {backoff:.0f}s"
            self.restarts += 1
            time.sleep(backoff)
            backoff = min(backoff * 1.6, 15.0)

    def _drain(self):
        """按 `--- Message N ---` 切块；没有标记时退化为定时 flush。"""
        if MSG_MARK.search(self.buf):
            self.saw_mark = True
        if self.saw_mark:
            parts = MSG_MARK.split(self.buf)
            # 最后一段可能不完整，留着
            self.buf = parts[-1]
            for blk in parts[:-1]:
                if blk.strip():
                    self._emit(blk)
        else:
            now = time.time()
            if now - self.last_flush >= 0.4 and self.buf.strip():
                blk, self.buf = self.buf, ""
                self.last_flush = now
                self._emit(blk)

    def _emit(self, blk):
        try:
            self.on_block(blk)
            self.msgs += 1
            self.last_t = time.time()
            with SH["lock"]:
                SH["errors"].pop(self.name, None)
        except Exception as e:
            with SH["lock"]:
                SH["errors"][self.name] = f"{type(e).__name__}: {e}"

    def health(self):
        age = (time.time() - self.last_t) if self.last_t else None
        return {"msgs": self.msgs, "restarts": self.restarts,
                "age_s": round(age, 2) if age is not None else None,
                "alive": bool(self.p and self.p.poll() is None),
                "stale": bool(age is not None and age > self.stale)}


class Feed:
    """外部推送源（rclpy 二进制订阅），health 接口与 Stream 一致。

    为什么雷达必须走这条路：一条 /lidar_points 的 protobuf-text dump 实测
    **2,046,283 字节 / 249,649 行**（data 数组每字节一行），5Hz 就是 10MB/s 文本。
    Python 逐行读根本跟不上——实测 86 秒只处理了 1 条。这正是旧 collector
    每轮 spawn `--count 1` 把整机拖死的根因。改走 ROS2 桥拿 PointCloud2.data
    原始字节，零文本解析。
    """

    def __init__(self, name, topic, stale=6.0):
        self.name, self.topic, self.stale = name, topic, stale
        self.msgs = 0
        self.restarts = 0
        self.last_t = 0.0
        self.alive = False

    def push(self):
        self.msgs += 1
        self.last_t = time.time()
        with SH["lock"]:
            SH["errors"].pop(self.name, None)

    def health(self):
        age = (time.time() - self.last_t) if self.last_t else None
        return {"msgs": self.msgs, "restarts": self.restarts,
                "age_s": round(age, 2) if age is not None else None,
                "alive": self.alive, "src": "ros2",
                "stale": bool(age is not None and age > self.stale)}


def ros2_bridge(feeds):
    """rclpy 二进制订阅高频话题。需要 ROS2 环境（见 start_node.sh）。"""
    fl, fo = feeds.get("lidar"), feeds.get("odom")
    backoff = 2.0
    while not STOP.is_set():
        node = None
        ctx = None
        ex = None
        try:
            import rclpy
            from rclpy.node import Node
            from rclpy.qos import (QoSProfile, ReliabilityPolicy,
                                   HistoryPolicy)
            from sensor_msgs.msg import PointCloud2
            from nav_msgs.msg import Odometry

            # 用私有 Context，不碰全局单例：
            # 全局 rclpy.init() 只能调一次，重连时会报
            # "Context.init() must only be called once" 然后永远起不来。
            from rclpy.context import Context
            from rclpy.executors import SingleThreadedExecutor
            ctx = Context()
            ctx.init()
            node = Node("dog_node_bridge", context=ctx)
            # 私有 context 必须配私有 executor，
            # rclpy.spin_once() 走的是全局 context，会报 AttributeError: __enter__
            ex = SingleThreadedExecutor(context=ctx)
            ex.add_node(node)
            q = QoSProfile(depth=2,
                           reliability=ReliabilityPolicy.BEST_EFFORT,
                           history=HistoryPolicy.KEEP_LAST)

            def on_pc(m):
                step = int(m.point_step or 26)
                buf = np.frombuffer(m.data, dtype=np.uint8)
                n = len(buf) // step
                if n <= 0:
                    return
                a = buf[:n * step].reshape(n, step)
                pts = np.frombuffer(a[:, 0:12].tobytes(),
                                    dtype=np.float32).reshape(n, 3)
                d = np.linalg.norm(pts, axis=1)
                keep = (d > 0.05) & (d < 12.0) & np.isfinite(d)
                pts, d = pts[keep], d[keep]
                raw_n = int(len(pts))
                if len(pts) > 900:
                    # 按「固定角度格」抽稀，不按数组下标等距抽。
                    # 下标抽稀的致命问题：raw_n 每帧都在变（6437~6699），
                    # np.linspace 每帧挑中的是不同的物理点，两帧点集对不上，
                    # 下游 ICP 配准会把抽样差异当成位移 ——
                    # 实测静止时残差 p90 达 0.058m，阈值被抬到 0.116m，
                    # 5cm/s 的标定爬行永远达不到，机身永远量不出来。
                    # 角度格固定 → 每帧挑中的是大致同一批物理方向，配准才稳。
                    ang = np.arctan2(pts[:, 1], pts[:, 0])
                    bin_id = np.floor((ang + np.pi) / (2 * np.pi) * 900).astype(np.int64)
                    _, idx = np.unique(bin_id, return_index=True)
                    idx.sort()
                    pts, d = pts[idx], d[idx]
                with SH["lock"]:
                    SH["lidar"] = [
                        [round(float(p[0]), 3), round(float(p[1]), 3),
                         round(float(p[2]), 3), round(float(x), 3)]
                        for p, x in zip(pts, d)]
                    SH["lidar_meta"] = {"frame": m.header.frame_id,
                                        "raw_points": raw_n,
                                        "kept": int(len(pts)),
                                        "stride": step, "src": "ros2"}
                    stamp("lidar")
                if fl:
                    fl.push()

            def on_od(m):
                p = m.pose.pose.position
                o = m.pose.pose.orientation
                yaw = 2.0 * math.atan2(o.z, o.w)
                with SH["lock"]:
                    SH["pose"] = {"x": round(float(p.x), 4),
                                  "y": round(float(p.y), 4),
                                  "z": round(float(p.z), 4),
                                  "yaw": round(yaw, 4),
                                  "frame": m.header.frame_id,
                                  "child": m.child_frame_id,
                                  "publisher": "ros2_bridge"}
                    stamp("pose")
                if fo:
                    fo.push()

            node.create_subscription(PointCloud2, "/lidar_points", on_pc, q)
            node.create_subscription(Odometry, "/odometry", on_od, q)

            # 固件自己的「机器语」播报 —— 狗说「我出不去了/救救我」走的是这条，
            # 不是 GPT 写的台词。tts_code 就是 machine_language_name，
            # reason 是它为什么播。这是狗在告诉我们它的安全系统判定了什么，
            # 比我猜它为什么不动可靠得多，必须收下来。
            def on_voice(m):
                try:
                    if getattr(m, "payload_type", 0) != 15:   # MACHINE_LANGUAGE
                        return
                    ml = m.payload_machine_language_event
                    rec = {"phase": int(ml.phase), "code": str(ml.tts_code),
                           "reason": str(ml.reason), "t": time.time()}
                    with SH["lock"]:
                        SH["machine_lang"] = rec
                        SH.setdefault("machine_log", []).append(rec)
                        del SH["machine_log"][:-40]
                    log("机器语 code=%s phase=%s reason=%s"
                        % (rec["code"], rec["phase"], rec["reason"]))
                except Exception:
                    pass

            try:
                from aorta_msgs.msg import VoiceEvent
                node.create_subscription(VoiceEvent, "/voice/event", on_voice, q)
                log("voice/event 订阅上了（听固件安全播报）")
            except Exception as e:
                log("voice/event 订阅失败 %s" % e)

            # 运动事件：固件拒绝执行动作时会在这里给出 reason
            def on_loco_ev(m):
                try:
                    rec = {"name": str(m.event_name),
                           "action": str(m.action_name),
                           "ok": bool(m.success),
                           "reason": str(m.reason), "t": time.time()}
                    if not rec["ok"] or rec["reason"]:
                        with SH["lock"]:
                            SH["loco_event"] = rec
                            SH.setdefault("loco_log", []).append(rec)
                            del SH["loco_log"][:-40]
                        log("运动事件 %s ok=%s reason=%s"
                            % (rec["name"], rec["ok"], rec["reason"]))
                except Exception:
                    pass

            try:
                from software_msgs.msg import LocomotionEvent
                node.create_subscription(LocomotionEvent, "/locomotion/event",
                                         on_loco_ev, q)
                log("locomotion/event 订阅上了")
            except Exception as e:
                log("locomotion/event 订阅失败 %s" % e)

            # ---- 真撞检测信号（2026-12-07）----
            # /bms_state 走快路径订一份（文本轮询只有 0.83Hz 且不带历史），
            # 电流历史给 autonomy 的撞判定做基线比对。
            def on_bms_raw(m):
                try:
                    t = time.time()
                    cur = abs(int(getattr(m, "current_ma", 0) or 0))
                    with SH["lock"]:
                        h = SH.setdefault("bms_cur_hist", [])
                        h.append((t, cur))
                        del h[:-20]
                except Exception:
                    pass

            # /imu_raw：|a| 冲击是撞判定主信号。单位 g，静息 1.02。
            # depth 8 + 桥循环 0.02s 一拍：~50Hz 抽样覆盖 100Hz 流，
            # 50-200ms 的撞击瞬峰漏不掉（步态峰 1.47g 距阈值 2.0g 有余量）。
            def on_imu(m):
                try:
                    ax = float(m.linear_acceleration.x)
                    ay = float(m.linear_acceleration.y)
                    az = float(m.linear_acceleration.z)
                    a = (ax * ax + ay * ay + az * az) ** 0.5
                    t = time.time()
                    with SH["lock"]:
                        SH["imu"] = {"a": round(a, 3), "ax": round(ax, 2),
                                     "ay": round(ay, 2), "az": round(az, 2),
                                     "t": t}
                        h = SH.setdefault("imu_hist", [])
                        h.append((t, round(a, 3)))
                        del h[:-300]
                except Exception:
                    pass

            q_i = QoSProfile(
                reliability=ReliabilityPolicy.BEST_EFFORT,
                history=HistoryPolicy.KEEP_LAST, depth=8)
            try:
                from lowlevel_msg.msg import BmsState
                node.create_subscription(BmsState, "/bms_state", on_bms_raw, q)
                log("bms_state(rclpy) 订阅上了")
            except Exception as e:
                log("bms_state 订阅失败 %s" % e)
            try:
                from sensor_msgs.msg import Imu
                node.create_subscription(Imu, "/imu_raw", on_imu, q_i)
                log("imu_raw 订阅上了")
            except Exception as e:
                log("imu_raw 订阅失败 %s" % e)
            for f in feeds.values():
                f.alive = True
            log("ros2 bridge up（PointCloud2 + Odometry，二进制零解析）")
            backoff = 2.0
            last_msg = time.time()
            while not STOP.is_set():
                # 排水模式：先非阻塞地批量处理就绪回调（一拍最多 24 个，
                # 吃得下 imu 110Hz + lidar 3.2Hz），再阻塞等 0.2s。
                # 为什么不用 0.02s 热循环：实测把 CPU 打满后厂商雷达发布
                # 会饿死（lidar silent >6s 每 8s 重建一轮，审计项 #2 现场）；
                # 为什么不用单发 spin_once(0.2)：一拍只处理 1 个回调，
                # 110Hz 的 imu 会积压在 depth8 队列里被覆盖丢帧。
                for _ in range(24):
                    ex.spin_once(timeout_sec=0.0)
                ex.spin_once(timeout_sec=0.2)
                with SH["lock"]:
                    t = SH["ts"].get("lidar", 0.0)
                if t > last_msg:
                    last_msg = t
                elif time.time() - last_msg > 6.0:
                    # 雷达断电 ≠ 链路死亡（2026-12-07 实测根因，审计 #2）：
                    # 趴窝 QUIET_PASSIVE 时 /lidar_points 发布者还在但零数据，
                    # 狗一站起来 ~15s 内恢复出流。重建桥救不了断电的传感器，
                    # 反而每 8s 空转一轮（当晚 119 次重启就是这么来的）。
                    # 只有「站着还静默」才真是订阅死了 —— 才值得重建。
                    with SH["lock"]:
                        posture = (SH.get("locomotion") or {}).get("posture") or ""
                    if posture == "STANDING":
                        raise RuntimeError(
                            "lidar silent >6s while STANDING, rebuild bridge")
        except Exception as e:
            log(f"ros2 bridge error {type(e).__name__}: {e}")
            with SH["lock"]:
                SH["errors"]["ros2"] = f"{type(e).__name__}: {e}"
        finally:
            for f in feeds.values():
                f.alive = False
            try:
                if ex is not None:
                    if node is not None:
                        ex.remove_node(node)
                    ex.shutdown()
            except Exception:
                pass
            try:
                if node is not None:
                    node.destroy_node()
            except Exception:
                pass
            try:
                if ctx is not None:
                    ctx.shutdown()
            except Exception:
                pass
        if STOP.is_set():
            break
        for f in feeds.values():
            f.restarts += 1
        time.sleep(backoff)
        backoff = min(backoff * 1.5, 15.0)


# ---------------- 各话题的解析回调 ----------------
def on_lidar(out):
    if "data:" not in out:
        return
    stride = int(parse_str(out, "point_stride") or 26)
    raw = parse_data_array(out, "data")
    n = len(raw) // stride
    if n <= 0:
        return
    a = np.frombuffer(raw[:n * stride], dtype=np.uint8).reshape(n, stride)
    pts = np.frombuffer(a[:, 0:12].tobytes(), dtype=np.float32).reshape(n, 3)
    d = np.linalg.norm(pts, axis=1)
    keep = (d > 0.05) & (d < 12.0)
    pts, d = pts[keep], d[keep]
    raw_n = int(len(pts))
    if len(pts) > 900:
        idx = np.linspace(0, len(pts) - 1, 900).astype(int)
        pts, d = pts[idx], d[idx]
    with SH["lock"]:
        SH["lidar"] = [[round(float(p[0]), 3), round(float(p[1]), 3),
                        round(float(p[2]), 3), round(float(x), 3)]
                       for p, x in zip(pts, d)]
        SH["lidar_meta"] = {"frame": parse_str(out, "frame_id"),
                            "raw_points": raw_n, "kept": int(len(pts)),
                            "stride": stride}
        stamp("lidar")


def on_odom(out):
    if "pose_position" not in out:
        return
    p = parse_block(out, "pose_position")
    q = parse_block(out, "pose_orientation")
    yaw = 2.0 * np.arctan2(q.get("z", 0.0), q.get("w", 1.0)) if q else 0.0
    with SH["lock"]:
        SH["pose"] = {"x": round(p.get("x", 0), 4), "y": round(p.get("y", 0), 4),
                      "z": round(p.get("z", 0), 4), "yaw": round(float(yaw), 4),
                      "frame": parse_str(out, "frame_id"),
                      "child": parse_str(out, "child_frame_id"),
                      "publisher": parse_str(out, "publisher_node")}
        stamp("pose")


def on_loco(out):
    if "posture" not in out:
        return
    with SH["lock"]:
        SH["locomotion"] = {"posture": parse_str(out, "posture"),
                            "motion": parse_str(out, "motion"),
                            "current_action": parse_str(out, "current_action"),
                            "source": parse_str(out, "source"),
                            "heartbeat_seq": parse_num(out, "heartbeat_seq")}
        stamp("locomotion")


def on_bms(out):
    if "soc_percent" not in out:
        return
    with SH["lock"]:
        SH["bms"] = {"soc": parse_num(out, "soc_percent"),
                     "soh": parse_num(out, "soh_percent"),
                     "voltage_mv": parse_num(out, "voltage_mv"),
                     "current_ma": parse_num(out, "current_ma"),
                     "charging": parse_bool(out, "is_charger_connected"),
                     "charge_state": parse_str(out, "charge_state")}
        stamp("bms")


def on_sm(out):
    with SH["lock"]:
        SH["sm"] = {"raw": out.strip()[:1200]}
        stamp("sm")


def on_servo(out):
    with SH["lock"]:
        SH["servo"] = {"raw": out.strip()[:1200]}
        stamp("servo")


def on_det(out):
    boxes = [[float(m.group(1)), float(m.group(2))]
             for m in re.finditer(r"center_x:\s*(-?[\d.]+)[\s\S]{0,400}?"
                                  r"center_y:\s*(-?[\d.]+)", out)]
    with SH["lock"]:
        SH["detections"] = boxes[:40]
        stamp("detections")


STREAMS = []


# ---------------- 图像：唯一保留的请求-响应采集 ----------------
def loop_stereo():
    """图像是 service call（请求-响应），无法流式。
    但它是**单线程、并发 1、超时 killpg**，所以进程数恒定为 0 或 1。"""
    req = ('{"request":[{"channel_id":0,"width":640,"height":480,'
           '"quality":80,"undistort":false},'
           '{"channel_id":1,"width":640,"height":480,'
           '"quality":80,"undistort":false}]}')
    while not STOP.is_set():
        out, rc, err = run_once(aorta_argv("service", "call",
                                 "/get_jpeg_images", req), timeout=15)
        if rc == 0 and "response" in out:
            try:
                body = out.split("response:")[1]
                arrs, i = [], 0
                while True:
                    k = body.find("data: [", i)
                    if k < 0:
                        break
                    b = parse_data_array(body[k:], "data")
                    if b:
                        arrs.append(b)
                    i = k + 10
                    if len(arrs) >= 2:
                        break
                if arrs:
                    with SH["lock"]:
                        SH["left"] = arrs[0]
                        SH["right"] = arrs[1] if len(arrs) > 1 else arrs[0]
                        SH["cam_meta"] = {"frame": parse_str(body, "frame_id"),
                                          "publisher": parse_str(out, "publisher_node")}
                        stamp("stereo")
                        SH["errors"].pop("stereo", None)
            except Exception as e:
                with SH["lock"]:
                    SH["errors"]["stereo"] = f"{type(e).__name__}: {e}"
        else:
            with SH["lock"]:
                SH["errors"]["stereo"] = f"rc={rc} {err[:80]}"
        STOP.wait(0.5)


# ---------------- 动作：单 worker 队列 ----------------
ACTION_Q: list = []
ACTION_LOCK = threading.Lock()
ACTION_CV = threading.Condition(ACTION_LOCK)
ACTION_BUSY = {"n": 0}


def action_worker():
    """所有动作串行执行，并发硬上限 1。超时 killpg，绝不堆积。"""
    while not STOP.is_set():
        with ACTION_CV:
            while not ACTION_Q and not STOP.is_set():
                ACTION_CV.wait(0.5)
            if STOP.is_set():
                return
            job = ACTION_Q.pop(0)
            ACTION_BUSY["n"] = 1
        try:
            goal = job["goal"]
            path = os.path.join(HOME, "_act.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(goal, f, ensure_ascii=False)
            out, rc, err = run_once(
                aorta_argv("action", "send", "--non-blocking",
                 "--json", "@" + path, "/rcp/execute_task"), timeout=20)
            gid = re.search(r"--goal-id\s+([0-9a-fA-F-]+)", out)
            sec = re.search(r"--goal-secret\s+([0-9a-fA-F]+)", out)
            if not gid:
                job["result"] = {"ok": False, "send": out[-400:], "err": err[:200]}
                continue
            args = aorta_argv("action", "wait", "--goal-id", gid.group(1))
            if sec:
                args += ["--goal-secret", sec.group(1)]
            args += ["--timeout", str(job.get("timeout", 5)), ACTION_NAME]
            wout, wrc, werr = run_once(args, timeout=job.get("timeout", 5) + 6)
            status = re.search(r"Status:\s*(\S+)", wout)
            st = status.group(1) if status else ("PENDING" if wrc != 0 else "UNKNOWN")
            if st == "PENDING" and sec:
                run_once(aorta_argv("action", "cancel", "--goal-id", gid.group(1),
                          "--goal-secret", sec.group(1), ACTION_NAME), timeout=8)
            job["result"] = {"ok": st in ("SUCCEEDED", "SUCCESS"),
                             "status": st, "send": out[-400:], "wait": wout[-600:]}
        except Exception as e:
            job["result"] = {"ok": False, "err": f"{type(e).__name__}: {e}"}
        finally:
            ACTION_BUSY["n"] = 0
            job["done"].set()


def submit_action(goal, timeout=5, wait_s=14):
    ev = threading.Event()
    job = {"goal": goal, "timeout": timeout, "done": ev, "result": None}
    with ACTION_CV:
        if len(ACTION_Q) >= 2:
            return {"ok": False, "err": "action queue full"}
        ACTION_Q.append(job)
        ACTION_CV.notify()
    if not ev.wait(wait_s):
        return {"ok": False, "status": "TIMEOUT", "err": "worker did not finish"}
    return job["result"] or {"ok": False, "err": "no result"}


# ---------------- 看门狗 + 状态落盘 ----------------
def thread_count():
    try:
        with open("/proc/self/status") as f:
            for l in f:
                if l.startswith("Threads:"):
                    return int(l.split()[1])
    except Exception:
        pass
    return -1


def system_thread_count():
    try:
        n = 0
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    with open(f"/proc/{pid}/status") as f:
                        for l in f:
                            if l.startswith("Threads:"):
                                n += int(l.split()[1])
                                break
                except Exception:
                    continue
        return n
    except Exception:
        return -1


def watchdog():
    """自救优先于拖死整机：系统线程数超阈值就主动退出，让守护重启本节点。"""
    limit = 8704
    try:
        import resource
        limit = resource.getrlimit(resource.RLIMIT_NPROC)[1]
        if limit <= 0 or limit > 100000:
            limit = 8704
    except Exception:
        pass
    os.makedirs(HOME, exist_ok=True)
    while not STOP.is_set():
        try:
            sys_thr = system_thread_count()
            with CHILD_LOCK:
                nchild = len(CHILDREN)
            hb = {"t": time.time(), "pid": os.getpid(),
                  "self_threads": thread_count(), "system_threads": sys_thr,
                  "children": nchild, "limit": limit,
                  "streams": {s.name: s.health() for s in STREAMS}}
            tmp = os.path.join(HOME, "heartbeat.json.tmp")
            with open(tmp, "w") as f:
                json.dump(hb, f)
            os.replace(tmp, os.path.join(HOME, "heartbeat.json"))
            # 子进程数恒定应为 7 流 + 1 图像 + 偶发动作；超过 20 说明泄漏
            if nchild > 20:
                log(f"WATCHDOG children={nchild} 泄漏，主动退出重启")
                os._exit(3)
            if sys_thr > 0 and limit > 0 and sys_thr > limit * 0.75:
                log(f"WATCHDOG system_threads={sys_thr}/{limit} 逼近上限，主动退出")
                os._exit(4)
        except Exception as e:
            log(f"watchdog error {type(e).__name__}: {e}")
        STOP.wait(2.0)


def persist():
    """状态落盘到 /userdata/vbot（持久），重启不丢。"""
    os.makedirs(HOME, exist_ok=True)
    while not STOP.is_set():
        try:
            with SH["lock"]:
                snap = {k: v for k, v in SH.items()
                        if k not in ("lock", "left", "right",
                                     "imu_hist", "bms_cur_hist")}
                snap["t"] = time.time()
            tmp = os.path.join(HOME, "state.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False, default=str)
            os.replace(tmp, os.path.join(HOME, "state.json"))
        except Exception:
            pass
        STOP.wait(2.0)


# ---------------- HTTP ----------------
def brief():
    now = time.time()
    with SH["lock"]:
        d = {k: SH[k] for k in ("pose", "lidar", "lidar_meta", "locomotion",
                                "bms", "sm", "servo", "detections",
                                "cam_meta", "errors", "hz")}
        # age_s：这一路数据距上次真正更新过了多久。避障据此判新鲜度。
        d["age_s"] = {k: round(now - v, 3) for k, v in SH["ts"].items()}
        d["t"] = now
        # 固件自己的安全播报与运动拒绝理由 —— 狗为什么不动，它自己会说
        d["machine_lang"] = SH.get("machine_lang")
        d["machine_log"] = list(SH.get("machine_log") or [])[-12:]
        d["loco_event"] = SH.get("loco_event")
        d["loco_log"] = list(SH.get("loco_log") or [])[-12:]
        # 真撞检测信号（历史截尾，防 JSON 膨胀）
        d["imu"] = dict(SH.get("imu") or {})
        d["imu_hist"] = list(SH.get("imu_hist") or [])[-60:]
        d["bms_cur_hist"] = list(SH.get("bms_cur_hist") or [])[-12:]
        return d


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False,
                                    default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            f = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "dog_panel.html")
            if os.path.exists(f):
                return self._send(200, open(f, "rb").read(),
                                  "text/html; charset=utf-8")
            return self._json({"ok": True, "node": "dog_node"})
        if p == "/api/brief":
            return self._json(brief())
        if p == "/api/state":
            with SH["lock"]:
                # 图像字节绝不进 /api/state：曾把 left/right 整包塞进 JSON，
                # 单次响应 237KB / 1.3s，面板每 400ms 轮询一次直接把狗压死
                # （审计实测）。要图走 /api/left.jpg / /api/right.jpg，只给长度。
                d = {k: v for k, v in SH.items()
                     if k not in ("lock", "left", "right")}
                d["left_len"], d["right_len"] = len(SH["left"]), len(SH["right"])
                d["t"] = time.time()
            return self._json(d)
        if p == "/api/health":
            with CHILD_LOCK:
                nchild = len(CHILDREN)
            return self._json({
                "pid": os.getpid(), "uptime_s": round(time.time() - T0, 1),
                "self_threads": thread_count(),
                "system_threads": system_thread_count(),
                "children": nchild,
                "action_busy": ACTION_BUSY["n"], "action_queued": len(ACTION_Q),
                "streams": {s.name: s.health() for s in STREAMS},
                "errors": SH["errors"],
                "arch": "persistent-streams (zero steady-state spawn)",
            })
        if p in ("/api/left.jpg", "/api/right.jpg"):
            with SH["lock"]:
                b = SH["left"] if p.endswith("left.jpg") else SH["right"]
            if not b:
                return self._send(204, b"", "image/jpeg")
            return self._send(200, b, "image/jpeg")
        if p == "/api/map":
            f = "/tmp/grid_map.png"
            if os.path.exists(f):
                return self._send(200, open(f, "rb").read(), "image/png")
            return self._send(204, b"", "image/png")
        if p == "/api/mapmeta":
            f = "/tmp/grid_map.json"
            if os.path.exists(f):
                return self._send(200, open(f, "rb").read(), "application/json")
            return self._json({})
        if p == "/api/auto":
            d = _auto().stats()
            d["vel"] = VEL.info() if VEL is not None else {"inited": False}
            return self._json(d)
        return self._json({"err": "not found"}, 404)

    def do_POST(self):
        p = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        if p == "/api/action":
            return self._json(submit_action(body.get("goal") or {},
                                            timeout=int(body.get("timeout", 5))))
        if p == "/api/wake":
            steps = []
            for svc, arg in (("/system/power_saving/enable", "{}"),
                             ("/locomotion/control_enable", '{"enable":true}'),
                             ("/locomotion/set_run_mode", '{"mode":0}')):
                o, rc, e = run_once(aorta_argv("service", "call", svc, arg), timeout=10)
                steps.append({"svc": svc, "rc": rc, "out": o[-200:]})
            return self._json({"ok": True, "steps": steps})
        if p == "/api/auto/start":
            try:
                _ensure_vel()
                if not VEL.start(vx=0.0, vy=0.0, wz=0.0):
                    return self._json({"ok": False, "err": "velocity init failed"})
                a = _auto()
                g = body.get("goal")
                a.start(goal=g, src=body.get("src", "api"))
                return self._json({"ok": True, "auto": True, "stats": a.stats()})
            except Exception as e:
                return self._json({"ok": False, "err": "%s: %s" % (type(e).__name__, e)})
        if p == "/api/auto/stop":
            _auto().stop()
            return self._json({"ok": True, "auto": False})
        if p == "/api/auto/goal":
            try:
                _auto().set_goal(body["x"], body["y"], body.get("src", "gpt"))
                return self._json({"ok": True})
            except Exception as e:
                return self._json({"ok": False, "err": str(e)})
        if p == "/api/auto/goal/clear":
            _auto().clear_goal()
            return self._json({"ok": True})
        if p == "/api/auto/reset":
            _auto().reset_map()
            return self._json({"ok": True})
        if p == "/api/auto/calibrate":
            # 量机身：爬 <=10cm，帧差分离自身回波，从自身点量半宽/鼻端/角半径。
            # 没量出来之前自主移动一律被 unlearned 闸拦住 —— 不填猜测值。
            # 必须先建好速度发布器：_cal_run 里 vel 是开局取一次的，
            # 节点刚重启时 VEL 还是 None，标定就会全程「算了速度但没人发」。
            _ensure_vel()
            return self._json(_auto().calibrate())
        if p == "/api/auto/veto":
            # 视觉看到雷达看不见的东西（玻璃/细杆/悬垂物）→ 带 TTL 的否决
            a = _auto()
            a.set_veto(body.get("ttl", 8.0), body.get("reason", "vision"),
                       body.get("info"))
            return self._json({"ok": True, "veto_until": a.veto_until})
        if p == "/api/auto/veto/clear":
            _auto().clear_veto()
            return self._json({"ok": True})
        if p == "/api/auto/passages":
            # 视觉说「这儿有个口子」。只登记；能否真钻由 L0 每拍走廊校验决定。
            n = _auto().set_passages(body.get("items") or [], body.get("src", "vision"))
            return self._json({"ok": True, "accepted": n})
        if p == "/api/vel" or p == "/api/vel/stop":
            # 连续速度：常驻 rclpy 发布器 20Hz 维持租约，改方向只是改元组。
            # /api/action 每条要起 2~3 个 aorta CLI（send+wait+cancel），
            # 每个 discovery 1~3s，一步 5~10s；这条路毫秒级返回。
            if p == "/api/vel/stop":
                a = _auto()
                a.stop()
                a.external = False
                a.ext_cmd = (0.0, 0.0)    # 清外部原始指令，防 deadman 后残留
                a.charge_override = False
                a.raw_mode = False
                a.last_cmd = 0.0
                if VEL is not None:
                    try:
                        VEL.halt()
                    except Exception as e:
                        return self._json({"ok": False, "err": str(e)})
                return self._json({"ok": True, "stopped": True})
            try:
                _ensure_vel()
                vx = float(body.get("vx", 0.0))
                vy = float(body.get("vy", 0.0))
                wz = float(body.get("wz", 0.0))
                if not VEL.start(vx=vx, vy=vy, wz=wz):
                    return self._json({"ok": False, "err": "velocity init failed"})
                a = _auto()
                a.external = True          # 外部直接控速，L1 让位，L0 仍然守着
                a.auto = False
                # 写「外部原始指令」，不写 a.out —— out 是 L0 叠加斥力后的
                # 输出，把输出回喂输入会让斥力逐拍复利（原地转圈，审计#4）。
                a.ext_cmd = (vx, wz)
                a.charge_override = bool(body.get("override_charge", False))
                # raw 直通：绕过 L0 全部门控（用户指令 2026-12-06）。
                # 安全由控制脚本的槽宽/前停/无进展判据接管。
                a.raw_mode = bool(body.get("raw", False))
                a.last_cmd = time.time()
                a.ensure_threads()
                return self._json({"ok": True, "vx": vx, "vy": vy, "wz": wz,
                                   "deadman_s": VEL_DEADMAN_S,
                                   "min_clear": VEL_MIN_CLEAR})
            except Exception as e:
                return self._json({"ok": False, "err": "%s: %s" % (type(e).__name__, e)})
        if p == "/api/stop":
            # 全停 = 三样都要停：自主环 + 速度流 + 固件任务。
            # 之前只发 RCP stop，/vel_cmd 流和 L0 环还在跑（审计#6）。
            a = _auto()
            a.stop()
            a.external = False
            a.ext_cmd = (0.0, 0.0)
            a.raw_mode = False
            a.last_cmd = 0.0
            vel_halt_err = None
            if VEL is not None:
                try:
                    VEL.halt()
                except Exception as e:
                    vel_halt_err = str(e)
            goal = {"source": "robot_dog", "input_type": 1,
                    "input": {"task_id": f"stop{int(time.time())}", "nodes": []}}
            r = submit_action(goal, timeout=5)
            r["vel_halt_err"] = vel_halt_err
            return self._json(r)
        if p == "/api/run_mode":
            o, rc, e = run_once(aorta_argv("service", "call", "/locomotion/set_run_mode",
                                 json.dumps({"mode": int(body.get("mode", 0))})),
                                timeout=10)
            return self._json({"ok": rc == 0, "out": o[-300:]})
        if p == "/api/slam_mode":
            o, rc, e = run_once(aorta_argv("service", "call", "/slam/set_slam_mode",
                                 json.dumps({"mode": int(body.get("mode", 2))})),
                                timeout=12)
            return self._json({"ok": rc == 0, "out": o[-300:]})
        if p == "/api/speak":
            o, rc, e = run_once(aorta_argv("service", "call", "/speech/set_speak",
                                 json.dumps(body)), timeout=12)
            return self._json({"ok": rc == 0, "out": o[-300:]})
        return self._json({"err": "not found"}, 404)


T0 = time.time()


def main():
    os.makedirs(HOME, exist_ok=True)
    # 高频/大消息走 ROS2 二进制；低频小消息走 aorta 常驻流
    feeds = {"lidar": Feed("lidar", "/lidar_points", 6.0),
             "odom": Feed("odom", "/odometry", 4.0)}
    for f in feeds.values():
        STREAMS.append(f)
    specs = [("locomotion", "/locomotion/status", on_loco, 6.0),
             ("bms", "/bms_state", on_bms, 10.0),
             ("sm", "/system/sm_status", on_sm, 15.0),
             ("servo", "/servo/status", on_servo, 15.0),
             ("detections", "/perception/detections2d", on_det, 15.0)]
    for name, topic, fn, stale in specs:
        s = Stream(name, topic, fn, stale)
        STREAMS.append(s)
        s.start()
    threading.Thread(target=ros2_bridge, args=(feeds,), name="ros2",
                     daemon=True).start()
    for fn, nm in ((loop_stereo, "stereo"), (action_worker, "action"),
                   (watchdog, "watchdog"), (persist, "persist")):
        threading.Thread(target=fn, name=nm, daemon=True).start()
    log(f"架构=常驻流（{len(specs)} 个 aorta 进程 + ROS2 二进制桥，稳态零 spawn）")
    log(f"状态落盘={HOME}  看门狗=开  http://0.0.0.0:{PORT}/")
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STOP.set()
        with CHILD_LOCK:
            for p in list(CHILDREN.values()):
                killpg(p)


if __name__ == "__main__":
    main()
