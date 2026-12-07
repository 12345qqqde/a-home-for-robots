"""执行节点：抓取位姿 → 机械臂动作 → 执行结果事件。

有 MoveIt2 时走真实规划，没有时进入 dry-run：
只做可达性判断和时序仿真，照样发布 REACHED / GRASP_CLOSED 等事件，
让整条链路在桌面环境里也能端到端跑通。
"""
from __future__ import annotations

import time

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from geometry_msgs.msg import PoseStamped
    from std_msgs.msg import Bool, Float32, String

try:
    import moveit_commander  # type: ignore[import-not-found]
    HAS_MOVEIT = True
except Exception:  # pragma: no cover - 无 ROS 环境必然走到
    HAS_MOVEIT = False


class ArmExecutor(VisionNode):
    def __init__(self) -> None:
        super().__init__("arm_executor")

        self.dry_run = bool(self.param("dry_run", not HAS_MOVEIT))
        self.reach_limit = float(self.param("reach_limit", 0.600))
        self.action_duration = float(self.param("sim_action_duration", 0.8))

        self.create_subscription(PoseStamped, "/planning/grasp_pose", self._on_pose, 10)
        self.pub_status = self.create_publisher(String, "/execution/status", 10)
        self.pub_done = self.create_publisher(Bool, "/execution/complete", 10)

        self._busy = False
        self.get_logger().info(f"执行节点启动，dry_run={self.dry_run}")

    def _emit(self, text: str) -> None:
        self.pub_status.publish(String(data=text))
        self.get_logger().info(f"事件: {text}")

    def _on_pose(self, msg) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            self._execute(msg)
        finally:
            self._busy = False

    def _execute(self, pose: PoseStamped) -> None:
        p = pose.pose.position
        distance = float(np.sqrt(p.x ** 2 + p.y ** 2 + p.z ** 2))

        if distance > self.reach_limit:
            self._emit("UNREACHABLE")
            return

        # 预抓取 → 抓取 → 提升
        if self.dry_run:
            time.sleep(self.action_duration)
            self._emit("REACHED")
            time.sleep(self.action_duration)
            self._emit("GRASP_CLOSED")
            time.sleep(self.action_duration)
            # 视觉复核在真实系统里由 supervisor 触发，这里直接给确认
            self._emit("HOLD_CONFIRMED")
            self.pub_done.publish(Bool(data=True))
        else:
            self._move_to(pose)
            self._emit("REACHED")
            self._close_gripper()
            self._emit("GRASP_CLOSED")
            self._lift(pose)
            self.pub_done.publish(Bool(data=True))

    def _move_to(self, pose: PoseStamped) -> None:
        """真实执行时由 MoveIt2 接管，接口保留在这里。"""
        raise NotImplementedError("接入 MoveIt2 后在此实现笛卡尔运动")

    def _close_gripper(self) -> None:
        raise NotImplementedError("接入夹爪驱动后在此实现")

    def _lift(self, pose: PoseStamped) -> None:
        raise NotImplementedError("接入 MoveIt2 后在此实现提升动作")


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = ArmExecutor()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
