"""节点公共基类：参数声明、时钟、图像编码。

只做与 ROS 相关的脏活，算法一律回到 core 层。
"""
from __future__ import annotations

import time
from typing import Optional, Tuple

import numpy as np

try:
    import rclpy
    from rclpy.node import Node
    from sensor_msgs.msg import CameraInfo, Image
except ImportError:  # 允许在没有 ROS 的机器上导入做语法检查
    rclpy = None
    Node = object  # type: ignore[assignment, misc]
    Image = object  # type: ignore[assignment, misc]
    CameraInfo = object  # type: ignore[assignment, misc]


class VisionNode(Node):  # type: ignore[misc]
    """所有节点的基类，统一参数读取与图像编码。"""

    def __init__(self, node_name: str) -> None:
        super().__init__(node_name)  # type: ignore[misc]

    def param(self, name: str, default):
        """读参数，不存在就用默认值。"""
        # `has_parameter` is the rclpy API (there is no `has_param`).
        if not self.has_parameter(name):  # type: ignore[attr-defined]
            self.declare_parameter(name, default)  # type: ignore[attr-defined]
        return self.get_parameter(name).value  # type: ignore[attr-defined]

    def now(self) -> float:
        """返回秒级时间戳，供 core 层使用。"""
        if rclpy is not None and hasattr(self, "get_clock"):
            t = self.get_clock().now().nanoseconds * 1e-9  # type: ignore[attr-defined]
            if t > 0:
                return float(t)
        return time.time()

    def encode_image(self, image: np.ndarray, encoding: str = "bgr8") -> Image:
        """numpy 图像 → sensor_msgs/Image，不依赖 cv_bridge。"""
        img = np.ascontiguousarray(image)
        msg = Image()
        msg.height = int(img.shape[0])
        msg.width = int(img.shape[1])
        msg.encoding = encoding
        msg.is_bigendian = 0
        msg.step = int(img.shape[1] * img.shape[2]) if img.ndim == 3 else int(img.shape[1])
        msg.data = img.tobytes()

        stamp = self.get_clock().now().to_msg()  # type: ignore[attr-defined]
        msg.header.stamp = stamp
        msg.header.frame_id = "camera_color_optical_frame"
        return msg

    def fill_camera_info(self, msg: CameraInfo, width: int, height: int, fx: float, fy: float, cx: float, cy: float) -> None:
        msg.width = width
        msg.height = height
        msg.k = [fx, 0.0, cx, 0.0, fy, cy, 0.0, 0.0, 1.0]
        msg.distortion_model = "plumb_bob"
        msg.d = [0.0, 0.0, 0.0, 0.0, 0.0]
