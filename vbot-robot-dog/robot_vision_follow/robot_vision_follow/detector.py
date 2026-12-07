"""BPU 人体/人脸检测：把 hbm_runtime 封装成简单接口。

板子预置了 yolo11n_detect_nashp（80 类 COCO，含 person），
直接用 BPU 跑，不需要任何训练。

用法：
    det = BpuDetector()
    dets = det.detect(bgr_image)
    # dets: [{"cls": "person", "score": 0.78, "box": (x1,y1,x2,y2)}, ...]
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional, Tuple

import numpy as np

# 板端示例的前后处理工具
_DEMO_ROOT = "/app/pydev_demo"
if os.path.isdir(_DEMO_ROOT) and _DEMO_ROOT not in sys.path:
    sys.path.insert(0, _DEMO_ROOT)

DEFAULT_MODEL = "/opt/hobot/model/s600/basic/yolo11n_detect_nashp_640x640_nv12.hbm"
DEFAULT_LABELS = "/app/pydev_demo/detection_sample/ultralytics_yolo11/coco_classes.names"

# COCO 里 person 的类别 id
PERSON_CLASS_ID = 0


def _load_labels(path: str) -> List[str]:
    if not os.path.isfile(path):
        return [str(i) for i in range(80)]
    with open(path, encoding="utf-8") as fh:
        return [line.strip() for line in fh if line.strip()]


class BpuDetector:
    """YOLO11n on BPU。"""

    def __init__(
        self,
        model_path: str = DEFAULT_MODEL,
        labels_path: str = DEFAULT_LABELS,
        score_thres: float = 0.45,
        nms_thres: float = 0.45,
        bpu_cores: Optional[List[int]] = None,
    ) -> None:
        import hbm_runtime  # 板端才有

        from utils import preprocess_utils as preprocess  # noqa: E402
        from utils import postprocess_utils as postprocess  # noqa: E402

        self._pre = preprocess
        self._post = postprocess

        self.model = hbm_runtime.HB_HBMRuntime(model_path)
        self.model_name = self.model.model_names[0]
        self.input_names = self.model.input_names[self.model_name]
        self.output_names = self.model.output_names[self.model_name]
        self.input_shapes = self.model.input_shapes[self.model_name]
        self.output_quants = self.model.output_quants[self.model_name]

        self.input_h = self.input_shapes[self.input_names[0]][1]
        self.input_w = self.input_shapes[self.input_names[0]][2]

        self.score_thres = float(score_thres)
        self.nms_thres = float(nms_thres)
        self.conf_thres_raw = -np.log(1.0 / self.score_thres - 1.0)
        self.resize_type = 1
        self.classes_num = 80
        self.reg = 16
        self.strides = [8, 16, 32]
        self.anchor_sizes = [80, 40, 20]
        self.weights_static = np.arange(self.reg, dtype=np.float32)[np.newaxis, np.newaxis, :]

        self.labels = _load_labels(labels_path)

        if bpu_cores:
            self.set_scheduling(bpu_cores)

    # ------------------------------------------------------------------ 推理

    def set_scheduling(self, bpu_cores: List[int], priority: int = 0) -> None:
        """指定用哪些 BPU 核心。4 核可以跑 4 路并发。"""
        sched = {
            "priority": priority,
            "customId": 0,
            "bpu_cores": list(bpu_cores),
            "deviceId": 0,
        }
        try:
            self.model.set_scheduling_params({self.model_name: sched})
        except Exception as e:
            print(f"[detector] 设置调度失败: {e}", flush=True)

    def _pre_process(self, img: np.ndarray) -> Tuple[Dict, Dict]:
        """BGR → NV12 两路平面。

        这个模型把 NV12 拆成两个输入（images_y / images_uv），
        所以输入是双层字典 {model_name: {input_name: tensor}}，
        不能塞成单层 {input_name: tensor}——hbm_runtime 会把整张图当一个张量。
        """
        resize_img = self._pre.resized_image(img, self.input_w, self.input_h, self.resize_type)
        y, uv = self._pre.bgr_to_nv12_planes(resize_img)
        tensor = {
            self.model_name: {
                self.input_names[0]: y,
                self.input_names[1]: uv,
            }
        }
        return tensor, {"resize_shape": (resize_img.shape[1], resize_img.shape[0])}

    def _forward(self, tensor: Dict) -> Dict:
        return self.model.run(tensor)[self.model_name]

    def _post_process(self, outputs: Dict, meta: Dict, ori_shape: Tuple[int, int]) -> List[Dict]:
        fp32 = self._post.dequantize_outputs(outputs, self.output_quants)
        boxes, scores, ids = [], [], []

        for i, stride in enumerate(self.strides):
            cls_key = self.output_names[i * 2]
            box_key = self.output_names[i * 2 + 1]
            s, c, valid = self._post.filter_classification(fp32[cls_key], self.conf_thres_raw)
            if len(s) == 0:
                continue
            db = self._post.decode_boxes(
                fp32[box_key], valid, self.anchor_sizes[i], stride, self.weights_static,
            )
            boxes.append(db)
            scores.append(s)
            ids.append(c)

        if not boxes:
            return []

        dbboxes = np.concatenate(boxes, axis=0)
        scores = np.concatenate(scores, axis=0)
        ids = np.concatenate(ids, axis=0)

        keep = self._post.NMS(dbboxes, scores, ids, self.nms_thres)
        if len(keep) == 0:
            return []

        # scale_coords_back 签名: (xyxy, img_w, img_h, input_w, input_h, resize_type)
        # img_w/img_h 是原图尺寸，input_w/input_h 是网络输入尺寸
        xyxy = self._post.scale_coords_back(
            dbboxes[keep],
            ori_shape[1], ori_shape[0],
            self.input_w, self.input_h,
            self.resize_type,
        )

        out = []
        for (x1, y1, x2, y2), sc, cid in zip(xyxy, scores[keep], ids[keep]):
            cid = int(cid)
            out.append({
                "cls_id": cid,
                "cls": self.labels[cid] if cid < len(self.labels) else str(cid),
                "score": float(sc),
                "box": (float(x1), float(y1), float(x2), float(y2)),
            })
        return out

    def detect(self, img: np.ndarray) -> List[Dict]:
        """检测一张 BGR 图。"""
        if img is None or img.size == 0:
            return []
        tensor, meta = self._pre_process(img)
        outputs = self._forward(tensor)
        return self._post_process(outputs, meta, img.shape[:2])

    def detect_persons(self, img: np.ndarray) -> List[Dict]:
        """只返回人。"""
        return [d for d in self.detect(img) if d["cls_id"] == PERSON_CLASS_ID]

    @property
    def fps_hint(self) -> str:
        return f"YOLO11n {self.input_w}x{self.input_h} on BPU"
