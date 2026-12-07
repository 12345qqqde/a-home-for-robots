"""人脸识别节点：FaceArray → 填 person_id 与 similarity。

SFace 提特征，与底库做余弦比对，取最高分者作为候选。
阈值判据不在这里做最终裁决，交给 auth_gate 统一处理，
这样活体分数、质量分、识别分三者的组合逻辑只写一遍。
"""
from __future__ import annotations

import os
import sqlite3
from typing import Dict, List, Tuple

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from robot_vision_interfaces.msg import FaceArray
    from sensor_msgs.msg import Image


class FaceRecognizer(VisionNode):
    def __init__(self) -> None:
        super().__init__("face_recognizer")

        model_path = str(self.param("recognizer_model", "models/face_sface.onnx"))
        self.gallery_path = str(self.param("gallery", "data/face_gallery.sqlite3"))

        self.recognizer = None
        if os.path.exists(model_path):
            import cv2

            self.cv2 = cv2
            self.recognizer = cv2.FaceRecognizerSF.create(model_path, "")
            self.get_logger().info(f"SFace 已加载: {model_path}")
        else:
            self.get_logger().error(f"未找到 SFace 模型 {model_path}，识别不可用")

        self.gallery: Dict[str, np.ndarray] = {}
        self._load_gallery()

        self.create_subscription(Image, "/face/image_raw", self._on_image, 10)
        self.create_subscription(FaceArray, "/security/faces", self._on_faces, 10)
        self.pub = self.create_publisher(FaceArray, "/security/faces_id", 10)
        self._latest_image = None

    def _load_gallery(self) -> None:
        """从 sqlite 底库加载特征向量。没有底库就空跑，识别一律给 unknown。"""
        if not os.path.exists(self.gallery_path):
            self.get_logger().warning(f"未找到底库 {self.gallery_path}，识别将全部返回 unknown")
            return
        try:
            conn = sqlite3.connect(self.gallery_path)
            cur = conn.execute("SELECT person_id, feature FROM face_features")
            for person_id, blob in cur.fetchall():
                self.gallery[person_id] = np.frombuffer(blob, dtype=np.float32)
            conn.close()
            self.get_logger().info(f"底库加载完成，{len(self.gallery)} 人")
        except Exception as exc:
            self.get_logger().error(f"底库加载失败: {exc}")

    def _on_image(self, msg) -> None:
        self._latest_image = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)

    def _match(self, feature: np.ndarray) -> Tuple[str, float]:
        best_id, best_sim = "unknown", -1.0
        for person_id, ref in self.gallery.items():
            sim = float(np.dot(feature, ref) / (np.linalg.norm(feature) * np.linalg.norm(ref) + 1e-9))
            if sim > best_sim:
                best_id, best_sim = person_id, sim
        return best_id, best_sim

    def _on_faces(self, msg) -> None:
        if self._latest_image is None or self.recognizer is None:
            self.pub.publish(msg)
            return

        for f in msg.faces:
            x1, y1, x2, y2 = [int(v) for v in f.bbox]
            h, w = self._latest_image.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)
            if x2 <= x1 or y2 <= y1:
                continue
            try:
                aligned = self.recognizer.alignCrop(self._latest_image, self._face_row(f))
                feature = self.recognizer.feature(aligned).flatten()
                person_id, sim = self._match(feature)
                f.person_id = person_id
                f.similarity = float(sim)
            except Exception as exc:
                self.get_logger().error(f"识别失败: {exc}", throttle_duration_sec=2.0)

        self.pub.publish(msg)

    @staticmethod
    def _face_row(f) -> np.ndarray:
        return np.array([[f.bbox[0], f.bbox[1], f.bbox[2] - f.bbox[0], f.bbox[3] - f.bbox[1]]], dtype=np.float32)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = FaceRecognizer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
