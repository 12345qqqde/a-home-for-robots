"""任务状态机节点：把授权、检测、执行三类事件接进状态机。

状态机本身在 core 里，这里只做事件转译，方便单测覆盖迁移表。
"""
from __future__ import annotations

from .base_node import VisionNode, rclpy
from ._convert import auth_from_msg, block_from_msg

if rclpy is not None:
    from robot_vision_interfaces.msg import AuthResult, BlockArray, MissionState
    from std_msgs.msg import String

from ..core.state_machine import Event, MissionMachine


class MissionManager(VisionNode):
    def __init__(self) -> None:
        super().__init__("mission_manager")

        self.machine = MissionMachine()
        self.target_class = str(self.param("target_class", ""))
        self.machine.target_class = self.target_class or None

        self.pub_state = self.create_publisher(MissionState, "/mission/state", 10)
        self.pub_target = self.create_publisher(String, "/mission/target_block", 10)

        self.create_subscription(AuthResult, "/security/auth", self._on_auth, 10)
        self.create_subscription(BlockArray, "/perception/block_poses", self._on_blocks, 10)
        self.create_subscription(String, "/execution/status", self._on_execution, 10)

        self._authorized = False

    def _publish(self) -> None:
        snap = self.machine.snapshot()
        msg = MissionState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.state = snap.state.value
        msg.target_class = snap.target_class or ""
        msg.attempt = int(snap.attempt)
        msg.message = snap.message
        self.pub_state.publish(msg)

    def _on_auth(self, msg) -> None:
        auth = auth_from_msg(msg)

        if auth.authorized and self.machine.state.value == "IDLE":
            self.machine.transition(Event.START, "收到授权")
            self.machine.transition(Event.AUTHORIZED, f"授权人 {auth.person_id}")
            self._authorized = True
            self._publish()

        elif not auth.authorized and self.machine.state.value == "AUTHENTICATING":
            self.machine.transition(Event.UNAUTHORIZED, "人员核验未通过")
            self._publish()

    def _on_blocks(self, msg) -> None:
        if not self._authorized:
            return

        blocks = [block_from_msg(b) for b in msg.blocks]
        candidates = [b for b in blocks if b.graspable]

        if self.machine.state.value == "SCANNING":
            if candidates:
                best = max(candidates, key=lambda b: b.confidence)
                self.machine.transition(Event.BLOCK_FOUND, f"锁定 {best.id}")
                self.pub_target.publish(self._make_string(best.id))
            else:
                self.machine.transition(Event.NO_BLOCK, "视野内无可抓取目标")
            self._publish()

    def _on_execution(self, msg) -> None:
        event_map = {
            "REACHED": Event.REACHED,
            "UNREACHABLE": Event.UNREACHABLE,
            "GRASP_CLOSED": Event.GRASP_CLOSED,
            "GRASP_FAILED": Event.GRASP_FAILED,
            "HOLD_CONFIRMED": Event.HOLD_CONFIRMED,
            "HOLD_LOST": Event.HOLD_LOST,
            "PLACED": Event.PLACED,
            "ABORT": Event.ABORT,
            "RESET": Event.RESET,
        }
        event = event_map.get(msg.data.upper())
        if event is None:
            return

        if event is Event.RESET:
            self.machine.reset()
            self._authorized = False
            self._publish()
            return

        before = self.machine.state
        self.machine.transition(event, msg.data)
        if self.machine.state != before:
            self._publish()

    @staticmethod
    def _make_string(value: str):
        return String(data=value)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = MissionManager()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
