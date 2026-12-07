"""方块检测节点：彩色图 → BlockArray（只有图像信息，三维在 block_pose 里补）。

两个后端：
- ONNX YOLO：有模型文件时启用，正式方案。
- 颜色回退：没有模型时按 HSV 阈值分割，保证链路能先跑通，
  也是现场调试时判断"是模型问题还是光照问题"的对照基线。
"""
from __future__ import annotations

import os
from typing import List, Optional

import numpy as np

from .base_node import VisionNode, rclpy

if rclpy is not None:
    from robot_vision_interfaces.msg import Block, BlockArray
    from sensor_msgs.msg import Image

from ..core.types import BBox


class ColorFallback:
    """HSV 分段 + 形态学 + 连通域，按颜色找方块。"""

    RANGES = {
        "red": [((0, 90, 60), (10, 255, 255)), ((170, 90, 60), (180, 255, 255))],
        "green": [((45, 70, 60), (85, 255, 255))],
        "blue": [((100, 90, 60), (130, 255, 255))],
    }

    def __init__(self) -> None:
        import cv2

        self.cv2 = cv2
        self._kernel = np.ones((5, 5), np.uint8)

    def detect(self, image: np.ndarray, conf_threshold: float = 0.6) -> List[tuple]:
        cv2 = self.cv2
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        found: List[tuple] = []
        for class_id, (name, ranges) in enumerate(self.RANGES.items()):
            mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
            for lo, hi in ranges:
                mask |= cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._kernel)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._kernel)

            n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for i in range(1, n):
                x, y, w, h, area = stats[i]
                if area < 500:
                    continue
                # 矩形度越接近 1 越像方块，作为置信度的一部分
                rectangularity = area / float(w * h + 1e-6)
                conf = float(np.clip(0.4 + 0.6 * rectangularity, 0.0, 1.0))
                if conf < conf_threshold:
                    continue
                found.append((class_id, name, (x, y, x + w, y + h), conf))
        return found


class YoloOnnx:
    """YOLOv8n-seg ONNX 后端。模型存在时启用。"""

    def __init__(self, model_path: str) -> None:
        import onnxruntime as ort  # 局部导入，缺依赖时只影响这个后端

        self.session = ort.InferenceSession(model_path, providers=["CUDAExecutionProvider", "CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.input_size = tuple(self.session.get_inputs()[0].shape[2:4])

    def detect(self, image: np.ndarray, conf_threshold: float = 0.6) -> List[tuple]:
        import cv2

        h, w = image.shape[:2]
        blob = cv2.dnn.blobFromImage(image, 1.0 / 255.0, self.input_size, swapRB=True)
        outputs = self.session.run(None, {self.input_name: blob})[0][0]

        found: List[tuple] = []
        for row in outputs.T:
            score = float(row[4])
            if score < conf_threshold:
                continue
            cx, cy, bw, bh = row[:4]
            x1 = (cx - bw / 2) * w / self.input_size[0]
            y1 = (cy - bh / 2) * h / self.input_size[1]
            x2 = (cx + bw / 2) * w / self.input_size[0]
            y2 = (cy + bh / 2) * h / self.input_size[1]
            class_id = int(np.argmax(row[5:]))
            found.append((class_id, f"class_{class_id}", (x1, y1, x2, y2), score))
        return found


class BlockDetector(VisionNode):
    def __init__(self) -> None:
        super().__init__("block_detector")

        self.conf_threshold = float(self.param("conf_threshold", 0.60))
        model_path = str(self.param("model", "models/block_yolov8n.onnx"))

        if model_path and os.path.exists(model_path):
            self.backend = YoloOnnx(model_path)
            self.get_logger().info(f"使用 YOLO 后端: {model_path}")
        else:
            self.backend = ColorFallback()
            self.get_logger().warning("未找到 YOLO 模型，使用颜色回退后端")

        self.pub = self.create_publisher(BlockArray, "/perception/blocks", 10)
        self.create_subscription(Image, "/camera/color", self._on_image, 10)

    def _on_image(self, msg) -> None:
        image = np.frombuffer(msg.data, dtype=np.uint8).reshape(msg.height, msg.width, 3)
        detections = self.backend.detect(image, self.conf_threshold)

        out = BlockArray()
        out.header = msg.header
        for idx, (class_id, name, bbox, conf) in enumerate(detections):
            b = Block()
            b.header = msg.header
            b.id = f"blk_{msg.header.stamp.sec}_{idx}"
            b.class_id = int(class_id)
            b.class_name = name
            b.bbox = [float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])]
            b.confidence = float(conf)
            b.graspable = True
            b.visibility = 1.0
            out.blocks.append(b)

        self.pub.publish(out)


def main(args=None) -> None:
    if rclpy is None:
        raise SystemExit("未安装 rclpy")
    rclpy.init(args=args)
    node = BlockDetector()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()
