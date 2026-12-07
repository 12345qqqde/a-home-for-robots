"""深度增强节点：原生深度 + 学习重建 → 融合深度与逐像素置信度。

学习通道通过参数 `learned_topic` 挂进来（BridgeDepth 的输出），
没有这个话题时退化为直通，置信度按原生深度给。
"""
from __future__ import annotations

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from sensor_msgs.msg import Image

from ..core.depth_fusion import TemporalFilter, fuse_depth


def _to_numpy(msg) -> np.ndarray:
    arr = np.frombuffer(msg.data, dtype=np.uint8)
    if msg.encoding in ("32FC1",):
        return arr.view(np.float32).reshape(msg.height, msg.width).copy()
    if msg.encoding in ("16UC1",):
        return arr.view(np.uint16).reshape(msg.height, msg.width).astype(np.float32)
    if msg.encoding in ("mono8",):
        return arr.reshape(msg.height, msg.width).astype(np.float32)
    raise ValueError(f"unsupported encoding: {msg.encoding}")


class DepthEnhance(VisionNode):
    def __init__(self) -> None:
        super().__init__("depth_enhance")

        self.consistency = float(self.param("consistency_threshold", 0.02))
        self.alpha = float(self.param("temporal_alpha", 0.30))
        self.persistence = int(self.param("temporal_persistence", 3))

        self.filter = TemporalFilter(alpha=self.alpha, persistence=self.persistence)
        self.latest_learned: dict = {}

        self.pub_depth = self.create_publisher(Image, "/perception/depth_fused", 10)
        self.pub_conf = self.create_publisher(Image, "/perception/depth_conf", 10)

        self.create_subscription(Image, "/camera/aligned_depth", self._on_depth, 10)
        self.create_subscription(Image, "/camera/depth_learned", self._on_learned, 10)

    def _on_learned(self, msg) -> None:
        self.latest_learned = {"msg": msg}

    def _on_depth(self, msg) -> None:
        native = _to_numpy(msg)
        native[native <= 0] = np.nan

        if self.latest_learned:
            learned_msg = self.latest_learned["msg"]
            learned = _to_numpy(learned_msg)
            learned[learned <= 0] = np.nan
            if learned.shape != native.shape:
                self.get_logger().warning("学习深度与原生深度尺寸不一致，跳过融合", throttle_duration_sec=2.0)
                learned = np.full_like(native, np.nan)
        else:
            learned = np.full_like(native, np.nan)

        result = fuse_depth(native, learned, consistency_threshold=self.consistency)
        smoothed = self.filter.apply(result.depth)

        out = np.nan_to_num(smoothed, nan=0.0).astype(np.float32)
        conf = np.nan_to_num(result.confidence, nan=0.0).astype(np.float32)

        dmsg = self.encode_image(out, "32FC1")
        dmsg.header = msg.header
        self.pub_depth.publish(dmsg)

        cmsg = self.encode_image(conf, "32FC1")
        cmsg.header = msg.header
        self.pub_conf.publish(cmsg)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = DepthEnhance()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
