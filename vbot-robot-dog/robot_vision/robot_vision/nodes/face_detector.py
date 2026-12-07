"""人脸检测节点：彩色图 → FaceArray（bbox + 分数）。

用 OpenCV 自带的 YuNet ONNX，几 MB 大小，CPU 可实时。
模型缺失时节点不静默失败：明确报错并发布空结果，避免下游误判为"没人"。
"""
from __future__ import annotations

import os

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from robot_vision_interfaces.msg import Face, FaceArray
    from sensor_msgs.msg import Image


class FaceDetector(VisionNode):
    def __init__(self) -> None:
        super().__init__("face_detector")

        self.min_size = float(self.param("min_face_size", 80.0))
        model_path = str(self.param("detector_model", "models/face_yunet.onnx"))

        self.detector = None
        if os.path.exists(model_path):
            import cv2

            self.cv2 = cv2
            self.detector = cv2.FaceDetectorYN.create(model_path, "", (320, 320), 0.6, 0.3, 5000)
            self.get_logger().info(f"YuNet 已加载: {model_path}")
        else:
            self.get_logger().error(f"未找到 YuNet 模型 {model_path}，人脸检测不可用")

        self.pub = self.create_publisher(FaceArray, "/security/faces", 10)
        self.create_subscription(Image, "/face/image_raw", self._on_image, 10)

    def _on_image(self, msg) -> None:
        out = FaceArray()
        out.header = msg.header

        if self.detector is None:
            self.pub.publish(out)
            return

        image = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))

        try:
            ok, faces = self.detector.detect(image)
        except Exception as exc:  # 推理异常不能把节点拖死
            self.get_logger().error(f"人脸检测异常: {exc}", throttle_duration_sec=2.0)
            self.pub.publish(out)
            return

        if faces is None:
            self.pub.publish(out)
            return

        for row in faces:
            x, y, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
            if max(bw, bh) < self.min_size:
                continue
            f = Face()
            f.header = msg.header
            f.bbox = [x, y, x + bw, y + bh]
            f.score = float(row[-1])
            out.faces.append(f)

        self.pub.publish(out)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = FaceDetector()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
