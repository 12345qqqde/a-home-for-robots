"""官方连续速度输入驱动：/vel_cmd (geometry_msgs/Twist)。

依据 vbot-lab 文档 (docs/interfaces/locomotion.zh-CN.md)：
  * Aorta 原生路由 /locomotion/velocity_command 由 ROS 速度输入桥接
  * ROS 侧话题 /vel_cmd，类型 geometry_msgs/msg/Twist
  * **流式契约**：单发一条不会持续运动，必须按节奏连续发布
  * 退出时按控制流程停止，显式发零速度，再检查状态
  * 仅关闭终端不保证物理停止

为什么不用 `ros2 topic pub` CLI：
  每次调用都要等 discovery 匹配（1-2s），做不到 10Hz；
  且 QoS 靠 CLI 参数拼，容易不匹配（实测会卡 60s）。
  直接用 rclpy 发布，QoS 精确对齐 bridge 订阅端（RELIABLE / VOLATILE）。

QoS 必须与 bridge 订阅端**逐项一致**，否则消息发不进去（实测报
`incompatible QoS ... Last incompatible policy: LIVELINESS`）。

ros2 topic info /vel_cmd -v 实测 bridge 订阅端：
  Type: geometry_msgs/msg/Twist      Node: aorta_ros2_bridge
  Reliability: RELIABLE
  Durability: VOLATILE
  Deadline: 100 ms
  Liveliness: MANUAL_BY_TOPIC
  Liveliness lease duration: 250 ms

所以发布端要显式设 MANUAL_BY_TOPIC + 250ms 租约 + 100ms deadline。
MANUAL_BY_TOPIC 下必须持续 publish（或 assert_liveliness）维持租约，
20Hz 发布天然满足。
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# 安全限位（放代码里，不放 prompt —— RoboRSI 要求）
MAX_VX = 0.30          # 前进最大速度 m/s
MAX_VY = 0.20
MAX_WZ = 0.60          # 转向最大角速度 rad/s
RATE_HZ = 20.0         # 发布频率
STOP_PUBLISHES = 5     # 收尾零速发布次数


@dataclass
class VelocityDriver:
    """/vel_cmd 发布器（每个脚本生命周期内建一次）。"""

    topic: str = "/vel_cmd"
    rate_hz: float = RATE_HZ
    _node: object = field(default=None, repr=False)
    _pub: object = field(default=None, repr=False)
    _inited: bool = field(default=False, repr=False)
    _thread: object = field(default=None, repr=False)
    _stop_evt: object = field(default=None, repr=False)
    _cur: tuple = field(default=(0.0, 0.0, 0.0), repr=False)

    def _ensure(self) -> bool:
        if self._inited:
            return True
        try:
            import rclpy
            from geometry_msgs.msg import Twist
            from rclpy.node import Node
            from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

            if not rclpy.ok():
                rclpy.init(args=None)
            from rclpy.duration import Duration
            from rclpy.qos import LivelinessPolicy

            self._node = Node("robot_dog_velocity")
            # 逐项对齐 bridge 订阅端（见模块 docstring）
            qos = QoSProfile(depth=10)
            qos.reliability = ReliabilityPolicy.RELIABLE
            qos.durability = DurabilityPolicy.VOLATILE
            qos.liveliness = LivelinessPolicy.MANUAL_BY_TOPIC
            qos.liveliness_lease_duration = Duration(nanoseconds=250_000_000)
            qos.deadline = Duration(nanoseconds=100_000_000)
            self._pub = self._node.create_publisher(Twist, self.topic, qos)
            self._inited = True
            return True
        except Exception as e:
            print(f"[velocity] 初始化失败: {e}", flush=True)
            return False

    def _spin(self, n: int = 1) -> None:
        import rclpy

        for _ in range(n):
            rclpy.spin_once(self._node, timeout_sec=0.05)

    def _twist(self, vx: float, vy: float, wz: float):
        from geometry_msgs.msg import Twist

        m = Twist()
        m.linear.x = float(vx)
        m.linear.y = float(vy)
        m.linear.z = 0.0
        m.angular.x = 0.0
        m.angular.y = 0.0
        m.angular.z = float(wz)
        return m

    def send(self, vx: float = 0.0, vy: float = 0.0, wz: float = 0.0,
             duration: float = 1.0, rate: Optional[float] = None) -> Dict:
        """按官方流式契约连续发布速度，到时显式归零。

        返回可达距离的理论值（vx * duration），实际位移用里程计核对。
        """
        if not self._ensure():
            return {"ok": False, "reason": "发布器初始化失败"}

        # 安全限幅
        vx = max(-MAX_VX, min(MAX_VX, float(vx)))
        vy = max(-MAX_VY, min(MAX_VY, float(vy)))
        wz = max(-MAX_WZ, min(MAX_WZ, float(wz)))
        duration = max(0.0, float(duration))
        hz = rate or self.rate_hz

        msg = self._twist(vx, vy, wz)
        n = max(1, int(duration * hz))
        period = 1.0 / hz
        sent = 0
        t0 = time.perf_counter()
        try:
            for _ in range(n):
                self._pub.publish(msg)
                # MANUAL_BY_TOPIC：发布即声明存活，显式再 assert 一次更稳
                try:
                    self._pub.assert_liveliness()
                except Exception:
                    pass
                sent += 1
                self._spin(1)
                # 按绝对时间推进，避免累计漂移
                target = t0 + sent * period
                sleep = target - time.perf_counter()
                if sleep > 0:
                    time.sleep(sleep)
        finally:
            # 契约要求：退出前显式发零速度
            zero = self._twist(0.0, 0.0, 0.0)
            for _ in range(STOP_PUBLISHES):
                self._pub.publish(zero)
                self._spin(1)
                time.sleep(0.02)

        return {
            "ok": True,
            "vx": vx, "vy": vy, "wz": wz,
            "duration": round(duration, 2),
            "published": sent,
            "expected_distance": round(abs(vx) * duration, 3),
            "expected_yaw": round(wz * duration, 3),
        }

    # ---------------- 流式驱动（后台线程固定频率发布）----------------
    def start(self, vx: float = 0.0, vy: float = 0.0, wz: float = 0.0) -> bool:
        """启动后台发布线程。

        为什么必须用线程：每次读里程计要起 aorta 子进程（约 1s），
        如果和发布放在同一循环，发布频率会掉到 1Hz，
        低于 bridge 的 deadline(100ms) 和 liveliness 租约(250ms)，
        bridge 直接停止转发 —— 实测狗只挪了 0.05m。
        """
        if not self._ensure():
            return False
        vx = max(-MAX_VX, min(MAX_VX, float(vx)))
        vy = max(-MAX_VY, min(MAX_VY, float(vy)))
        wz = max(-MAX_WZ, min(MAX_WZ, float(wz)))
        self._cur = (vx, vy, wz)
        if self._thread is not None and self._thread.is_alive():
            return True
        self._stop_evt = threading.Event()

        def loop():
            msg = self._twist(*self._cur)
            period = 1.0 / self.rate_hz
            while not self._stop_evt.is_set():
                try:
                    cur = self._cur
                    msg = self._twist(*cur)
                    self._pub.publish(msg)
                    self._pub.assert_liveliness()
                except Exception:
                    break
                time.sleep(period)

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()
        return True

    def update(self, vx: Optional[float] = None, vy: Optional[float] = None,
               wz: Optional[float] = None) -> None:
        """运行中调整速度（线程下一拍生效）。"""
        cx, cy, cz = self._cur
        self._cur = (
            cx if vx is None else max(-MAX_VX, min(MAX_VX, float(vx))),
            cy if vy is None else max(-MAX_VY, min(MAX_VY, float(vy))),
            cz if wz is None else max(-MAX_WZ, min(MAX_WZ, float(wz))),
        )
        # update() 必须自己保证发布线程在跑。
        # 原实现只改元组，线程只有 start() 才起 —— 而自主环和标定环
        # 走的是 _ensure_vel()（只构造对象）+ update()，从没调过 start()。
        # 结果：速度算得对、硬闸也放行，但 /vel_cmd 一个字节都没发出去，
        # 狗当然一步都不走。这是「看起来全绿却不动」的元凶。
        if any(abs(v) > 1e-6 for v in self._cur):
            if self._thread is None or not self._thread.is_alive():
                self.start(*self._cur)

    def info(self) -> Dict:
        """发布器实况：有没有订阅者匹配上，是判断「发出去没人听」的唯一硬证据。"""
        if not self._inited or self._pub is None:
            return {"inited": False}
        try:
            n = self._pub.get_subscription_count()
        except Exception as e:
            n = -1
        return {
            "inited": True,
            "topic": self.topic,
            "subscribers": n,
            "thread_alive": bool(self._thread and self._thread.is_alive()),
            "cur": [round(v, 3) for v in self._cur],
            "rate_hz": self.rate_hz,
        }

    def halt(self, settle: float = 0.4) -> None:
        """停止后台线程并显式发零速（官方契约要求）。"""
        if self._stop_evt is not None:
            self._stop_evt.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._inited:
            self._cur = (0.0, 0.0, 0.0)
            zero = self._twist(0.0, 0.0, 0.0)
            for _ in range(STOP_PUBLISHES):
                try:
                    self._pub.publish(zero)
                except Exception:
                    break
                time.sleep(0.02)
        time.sleep(settle)

    def stop(self) -> Dict:
        self.halt(settle=0.2)
        return {"ok": True}

    def close(self) -> None:
        if not self._inited:
            return
        try:
            self.stop()
            self._node.destroy_node()
            import rclpy

            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass
        self._inited = False


def _odom_pose(aorta):
    """读里程计位姿 (x, y, yaw)。"""
    import re

    out = aorta.echo("/odometry", count=1, timeout=6)
    if not out:
        return None
    def g(block, key):
        m = re.search(rf"{block}:\s*\{{[^}}]*?{key}:\s*(-?[\d.eE+-]+)", out, re.S)
        return float(m.group(1)) if m else None
    x = g("pose_position", "x")
    y = g("pose_position", "y")
    qz = g("pose_orientation", "z")
    qw = g("pose_orientation", "w")
    yaw = 2.0 * math.atan2(qz, qw) if (qz is not None and qw is not None) else None
    return x, y, yaw


def move_closed_loop(target_m: float, aorta=None, speed: float = 0.25,
                     driver: Optional[VelocityDriver] = None,
                     tolerance: float = 0.06, timeout: float = 25.0) -> Dict:
    """按里程计闭环走固定距离。

    发布由后台线程以 20Hz 维持（满足 bridge 的 deadline 100ms / 租约 250ms），
    主线程慢速轮询里程计，到位立即归零。
    """
    drv = driver or VelocityDriver()
    if aorta is None:
        from .mission import Aorta

        aorta = Aorta()

    p0 = _odom_pose(aorta)
    if p0 is None or p0[0] is None:
        return {"ok": False, "reason": "里程计不可用", "moved_m": 0.0}

    sign = 1.0 if target_m >= 0 else -1.0
    sp = min(abs(speed), MAX_VX) * sign
    if not drv.start(vx=sp, vy=0.0, wz=0.0):
        return {"ok": False, "reason": "发布器初始化失败", "moved_m": 0.0}

    t0 = time.perf_counter()
    moved = 0.0
    try:
        while time.perf_counter() - t0 < timeout:
            time.sleep(0.15)
            cur = _odom_pose(aorta)
            if cur and cur[0] is not None:
                moved = math.hypot(cur[0] - p0[0], cur[1] - p0[1])
                if moved >= abs(target_m) - tolerance:
                    break
    finally:
        drv.halt(settle=0.3)

    ok = moved >= abs(target_m) - tolerance * 2
    return {
        "ok": ok,
        "target_m": round(target_m, 3),
        "moved_m": round(moved, 3),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "reason": None if ok else f"只走了 {moved:.2f}m / 目标 {target_m}m",
    }


def turn_closed_loop(target_rad: float, aorta=None, speed: float = 0.5,
                     driver: Optional[VelocityDriver] = None,
                     tolerance: float = 0.08, timeout: float = 15.0) -> Dict:
    """按里程计闭环转固定角度（正=逆时针）。"""
    drv = driver or VelocityDriver()
    if aorta is None:
        from .mission import Aorta

        aorta = Aorta()

    y0p = _odom_pose(aorta)
    if y0p is None or y0p[2] is None:
        return {"ok": False, "reason": "里程计不可用", "turned_rad": 0.0}
    y0 = y0p[2]

    sign = 1.0 if target_rad >= 0 else -1.0
    sp = min(abs(speed), MAX_WZ) * sign
    if not drv.start(vx=0.0, vy=0.0, wz=sp):
        return {"ok": False, "reason": "发布器初始化失败", "turned_rad": 0.0}

    t0 = time.perf_counter()
    turned = 0.0
    try:
        while time.perf_counter() - t0 < timeout:
            time.sleep(0.15)
            cur = _odom_pose(aorta)
            if cur and cur[2] is not None:
                d = cur[2] - y0
                turned = (d + math.pi) % (2 * math.pi) - math.pi
                if abs(turned) >= abs(target_rad) - tolerance:
                    break
    finally:
        drv.halt(settle=0.3)

    ok = abs(turned) >= abs(target_rad) - tolerance * 2
    return {
        "ok": ok,
        "target_rad": round(target_rad, 3),
        "turned_rad": round(turned, 3),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "reason": None if ok else f"只转了 {turned:.2f}rad / 目标 {target_rad}rad",
    }


def move_distance(distance_m: float, speed: float = 0.2,
                  driver: Optional[VelocityDriver] = None) -> Dict:
    """走固定距离（speed 决定时长）。distance_m 为负表示后退。"""
    d = float(distance_m)
    sp = min(abs(speed), MAX_VX)
    sign = 1.0 if d >= 0 else -1.0
    dur = min(abs(d) / sp, 6.0)
    drv = driver or VelocityDriver()
    return drv.send(vx=sign * sp, duration=dur)


def turn_angle(angle_rad: float, speed: float = 0.5,
               driver: Optional[VelocityDriver] = None) -> Dict:
    """原地转固定角度（正=逆时针）。"""
    a = float(angle_rad)
    sp = min(abs(speed), MAX_WZ)
    sign = 1.0 if a >= 0 else -1.0
    dur = min(abs(a) / sp, 4.0)
    drv = driver or VelocityDriver()
    return drv.send(wz=sign * sp, duration=dur)
