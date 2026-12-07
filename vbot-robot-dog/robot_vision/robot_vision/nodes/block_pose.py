"""方块位姿节点：BlockArray（图像） + 深度 → BlockArray（含三维位姿）。

点云处理顺序固定：反投影 → 体素降采样 → 离群点剔除 → 聚类 → RANSAC → 朝向。
任一环节失败就把 graspable 置 false，交给上层决定重拍还是换目标。
"""
from __future__ import annotations

import numpy as np

from .base_node import VisionNode, rclpy
from ._convert import block_from_msg, fill_block_msg

if rclpy is not None:
    from robot_vision_interfaces.msg import BlockArray
    from sensor_msgs.msg import CameraInfo, Image

from ..core.block_pose import deproject, estimate_pose, euclidean_cluster, remove_outliers, voxel_downsample
from ..core.types import Block


def _to_depth(msg) -> np.ndarray:
    arr = np.frombuffer(msg.data, dtype=np.uint8).view(np.float32).reshape(msg.height, msg.width).copy()
    arr[arr <= 0] = np.nan
    return arr


class BlockPose(VisionNode):
    def __init__(self) -> None:
        super().__init__("block_pose")

        self.voxel = float(self.param("voxel_size", 0.002))
        self.cluster_eps = float(self.param("cluster_tolerance", 0.015))
        self.cluster_min = int(self.param("cluster_min_points", 80))
        self.ransac_threshold = float(self.param("plane_ransac_threshold", 0.004))
        self.min_visibility = float(self.param("min_visibility", 0.60))

        self.intrinsics = None
        self.latest_depth: dict = {}

        self.create_subscription(CameraInfo, "/camera/camera_info", self._on_info, 10)
        self.create_subscription(Image, "/perception/depth_fused", self._on_depth, 10)
        self.create_subscription(BlockArray, "/perception/blocks", self._on_blocks, 10)
        self.pub = self.create_publisher(BlockArray, "/perception/block_poses", 10)

    def _on_info(self, msg) -> None:
        k = list(msg.k)
        if len(k) >= 8:
            self.intrinsics = (float(k[0]), float(k[4]), float(k[2]), float(k[5]))

    def _on_depth(self, msg) -> None:
        self.latest_depth = {"msg": msg, "arr": _to_depth(msg)}

    def _on_blocks(self, msg) -> None:
        if self.intrinsics is None or not self.latest_depth:
            return

        depth = self.latest_depth["arr"]
        h, w = depth.shape

        out = BlockArray()
        out.header = msg.header

        for b in msg.blocks:
            block = block_from_msg(b)
            x1, y1 = int(max(0, block.bbox.x1)), int(max(0, block.bbox.y1))
            x2, y2 = int(min(w, block.bbox.x2)), int(min(h, block.bbox.y2))
            if x2 <= x1 or y2 <= y1:
                continue

            mask = np.zeros((h, w), dtype=bool)
            mask[y1:y2, x1:x2] = True

            valid_in_box = np.isfinite(depth[y1:y2, x1:x2])
            visibility = float(np.count_nonzero(valid_in_box)) / max(int((x2 - x1) * (y2 - y1)), 1)

            pts = deproject(depth, self.intrinsics, mask=mask, stride=2)
            if len(pts) < 40:
                continue

            pts = voxel_downsample(pts, voxel=self.voxel)
            pts = remove_outliers(pts, k=8, std_ratio=2.0)
            clusters = euclidean_cluster(pts, eps=self.cluster_eps, min_points=max(10, self.cluster_min // 4))
            if not clusters:
                continue
            cluster = max(clusters, key=len)

            pose = estimate_pose(cluster, ransac_threshold=self.ransac_threshold)

            block.centroid = pose.centroid
            block.size = pose.extent
            block.yaw = pose.yaw
            block.visibility = visibility
            block.graspable = visibility >= self.min_visibility
            block.confidence = block.confidence * (0.5 + 0.5 * visibility) * pose.inlier_ratio

            msg_out = type(b)()
            fill_block_msg(msg_out, block)
            msg_out.header = msg.header
            out.blocks.append(msg_out)

        self.pub.publish(out)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = BlockPose()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
