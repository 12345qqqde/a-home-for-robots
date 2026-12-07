"""抓取规划节点：目标方块 → 候选抓取 → 取最优发布。

解析法优先，解析法给不出可行候选时把 blocked 置 true，
由上层决定是换目标还是切 GG-CNN2。
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .base_node import VisionNode, rclpy
from ._convert import block_from_msg

if rclpy is not None:
    from geometry_msgs.msg import PoseStamped
    from robot_vision_interfaces.msg import BlockArray
    from std_msgs.msg import Bool, Float32, String

from ..core.grasp import GraspConfig, analytic_grasps, rank_by_reach, select_target
from ..core.transforms import mat_to_quat


class GraspPlanner(VisionNode):
    def __init__(self) -> None:
        super().__init__("grasp_planner")

        self.cfg = GraspConfig(
            gripper_max_width=float(self.param("gripper_max_width", 0.080)),
            width_margin=float(self.param("width_margin", 0.002)),
            approach_height=float(self.param("approach_height", 0.080)),
            max_candidates=int(self.param("max_candidates", 3)),
            reach_limit=float(self.param("reach_limit", 0.600)),
        )

        self.target_block_id: Optional[str] = None

        self.create_subscription(String, "/mission/target_block", self._on_target, 10)
        self.create_subscription(BlockArray, "/perception/block_poses", self._on_blocks, 10)

        self.pub_pose = self.create_publisher(PoseStamped, "/planning/grasp_pose", 10)
        self.pub_width = self.create_publisher(Float32, "/planning/grasp_width", 10)
        self.pub_blocked = self.create_publisher(Bool, "/planning/grasp_blocked", 10)

    def _on_target(self, msg) -> None:
        self.target_block_id = msg.data or None

    def _on_blocks(self, msg) -> None:
        blocks = [block_from_msg(b) for b in msg.blocks]
        if self.target_block_id:
            blocks = [b for b in blocks if b.id == self.target_block_id]
        if not blocks:
            self.pub_blocked.publish(Bool(data=True))
            return

        target = select_target(blocks)
        if target is None:
            self.pub_blocked.publish(Bool(data=True))
            return

        grasps = analytic_grasps(target, self.cfg)
        grasps = rank_by_reach(grasps, reach_limit=self.cfg.reach_limit)
        if not grasps:
            self.pub_blocked.publish(Bool(data=True))
            return

        best = grasps[0]
        pose = PoseStamped()
        pose.header.stamp = self.get_clock().now().to_msg()
        pose.header.frame_id = "camera_color_optical_frame"
        pose.pose.position.x = float(best.position[0])
        pose.pose.position.y = float(best.position[1])
        pose.pose.position.z = float(best.position[2])

        m = np.array(best.rotation, dtype=np.float64)
        qx, qy, qz, qw = mat_to_quat(m)
        pose.pose.orientation.x = float(qx)
        pose.pose.orientation.y = float(qy)
        pose.pose.orientation.z = float(qz)
        pose.pose.orientation.w = float(qw)

        self.pub_pose.publish(pose)
        self.pub_width.publish(Float32(data=float(best.width)))
        self.pub_blocked.publish(Bool(data=False))
        self.get_logger().info(f"发布抓取 {best.tag}，开口 {best.width * 1000:.1f} mm")


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = GraspPlanner()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
