"""监控节点：汇总各模块心跳与置信度，输出健康报告与处置建议。

这是"置信度级联"的落点：别的节点只报分数，这里决定
继续执行、重拍、换视角还是中止。
"""
from __future__ import annotations

import json
import time
from typing import Dict

from .base_node import VisionNode, rclpy
from ._convert import auth_from_msg, block_from_msg

if rclpy is not None:
    from robot_vision_interfaces.msg import AuthResult, BlockArray
    from std_msgs.msg import String

from ..core.confidence import Cascade, Policy


class Supervisor(VisionNode):
    def __init__(self) -> None:
        super().__init__("supervisor")

        self.policy = Policy(
            execute=float(self.param("cascade_execute", 0.70)),
            retry_capture=float(self.param("cascade_retry_capture", 0.50)),
            change_view=float(self.param("cascade_change_view", 0.30)),
            abort_after_retries=int(self.param("cascade_abort_after_retries", 3)),
        )
        self.cascade = Cascade(self.policy)
        self.stale_after = float(self.param("stale_after", 1.0))

        self.last_seen: Dict[str, float] = {}
        self.last_conf: Dict[str, float] = {}

        self.create_subscription(BlockArray, "/perception/block_poses", self._on_blocks, 10)
        self.create_subscription(AuthResult, "/security/auth", self._on_auth, 10)
        self.pub_health = self.create_publisher(String, "/supervisor/health", 10)
        self.pub_action = self.create_publisher(String, "/supervisor/action", 10)

        period = 1.0 / max(float(self.param("heartbeat_hz", 10.0)), 1.0)
        self.timer = self.create_timer(period, self._tick)

    def _touch(self, stage: str) -> None:
        self.last_seen[stage] = time.time()

    def _on_blocks(self, msg) -> None:
        blocks = [block_from_msg(b) for b in msg.blocks]
        best = max((b.confidence for b in blocks), default=0.0)
        self._touch("detection")
        self.last_conf["detection"] = best

    def _on_auth(self, msg) -> None:
        auth = auth_from_msg(msg)
        self._touch("auth")
        self.last_conf["auth"] = auth.confidence if auth.authorized else 0.0

    def _tick(self) -> None:
        now = time.time()
        stale = [k for k, t in self.last_seen.items() if now - t > self.stale_after]
        conf = max(self.last_conf.values(), default=0.0)
        decision = self.cascade.evaluate(conf, "pipeline")

        report = {
            "stamp": now,
            "confidence": round(conf, 3),
            "stale": stale,
            "action": decision.action.value,
            "reason": decision.reason,
            "retries": self.cascade.snapshot(),
        }
        self.pub_health.publish(String(data=json.dumps(report, ensure_ascii=False)))
        self.pub_action.publish(String(data=decision.action.value))


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = Supervisor()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
