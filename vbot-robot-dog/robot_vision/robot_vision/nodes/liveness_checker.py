"""活体检测节点：FaceArray → 填 liveness 与 liveness_score。

关键约束：**失败即拒绝**。模型缺失、推理异常、分数过低，一律判为非活体。
安全类节点宁可误拒也不能误放行。
"""
from __future__ import annotations

import os

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from robot_vision_interfaces.msg import FaceArray
    from sensor_msgs.msg import Image


class LivenessChecker(VisionNode):
    def __init__(self) -> None:
        super().__init__("liveness_checker")

        model_path = str(self.param("liveness_model", "models/liveness_minifasnet.onnx"))
        self.threshold = float(self.param("liveness_threshold", 0.50))

        self.session = None
        self.input_size = (80, 80)
        if os.path.exists(model_path):
            try:
                import onnxruntime as ort

                self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
                shape = self.session.get_inputs()[0].shape
                if len(shape) == 4 and isinstance(shape[2], int):
                    self.input_size = (shape[3], shape[2])
                self.input_name = self.session.get_inputs()[0].name
                self.get_logger().info(f"活体模型已加载: {model_path}")
            except Exception as exc:
                self.get_logger().error(f"活体模型加载失败: {exc}")
        else:
            self.get_logger().error(f"未找到活体模型 {model_path}，所有核验将被拒绝")

        self.create_subscription(Image, "/face/image_raw", self._on_image, 10)
        self.create_subscription(FaceArray, "/security/faces_id", self._on_faces, 10)
        self.pub = self.create_publisher(FaceArray, "/security/faces_auth", 10)
        self._latest_image = None

    def _on_image(self, msg) -> None:
        self._latest_image = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)

    def _on_faces(self, msg) -> None:
        if self.session is None or self._latest_image is None:
            for f in msg.faces:
                f.liveness = False
                f.liveness_score = 0.0
            self.pub.publish(msg)
            return

        for f in msg.faces:
            x1, y1, x2, y2 = [int(v) for v in f.bbox]
            h, w = self._latest_image.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 <= x1 or y2 <= y1:
                f.liveness = False
                f.liveness_score = 0.0
                continue

            patch = self._latest_image[y1:y2, x1:x2]
            try:
                import cv2

                blob = cv2.dnn.blobFromImage(
                    patch, 1.0 / 255.0, self.input_size, mean=(0, 0, 0), swapRB=True
                ).astype(np.float32)
                score = float(np.squeeze(self.session.run(None, {self.input_name: blob})[0]).max())
            except Exception as exc:
                self.get_logger().error(f"活体推理失败: {exc}", throttle_duration_sec=2.0)
                score = 0.0

            f.liveness_score = score
            f.liveness = bool(score >= self.threshold)

        self.pub.publish(msg)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = LivenessChecker()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
