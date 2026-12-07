#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BPU 后端：用板载 hbm 模型跑检测，接口与 DnnYolo 完全一致。

依赖板子上自带的两样东西（RDK S100P 出厂就有，不用自己量化）：
    /opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm
    /app/pydev_demo/utils/{preprocess,postprocess}_utils.py
      —— 官方 demo 的 NV12 预处理和 DFL 解码，直接用，避免自己写错

用法：
    from bpu_detector import BpuYolo
    det = BpuYolo()                 # 默认就是上面那个 hbm
    dets = det(frame_bgr)           # [{'box': (x1,y1,x2,y2), 'conf': f, 'cls': 0}]

实测（S100P，yolo11n 640，BPU 单核）：1.37 ms/帧，722 FPS（hrt_model_exec perf）
"""

from __future__ import annotations

import os
import sys
import time

DEFAULT_HBM = "/opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm"
DEMO_ROOT = "/app/pydev_demo"
PERSON_CLASS = 0


def _import_utils():
    """官方 demo 的 utils 包，导入一次缓存住。"""
    if DEMO_ROOT not in sys.path:
        sys.path.append(DEMO_ROOT)
    import utils.preprocess_utils as preprocess   # noqa: E402
    import utils.postprocess_utils as postprocess  # noqa: E402
    return preprocess, postprocess


class BpuYolo:
    def __init__(self, model_path: str = DEFAULT_HBM, conf: float = 0.35,
                 iou: float = 0.45, bpu_cores=(0,), priority: int = 0):
        import hbm_runtime

        if not os.path.isfile(model_path):
            raise SystemExit("BPU 模型不存在: %s" % model_path)
        self.preprocess, self.postprocess = _import_utils()
        self.model = hbm_runtime.HB_HBMRuntime(model_path)

        self.model_path = model_path
        self.model_name = self.model.model_names[0]
        self.input_names = self.model.input_names[self.model_name]
        self.output_names = self.model.output_names[self.model_name]
        self.input_shapes = self.model.input_shapes[self.model_name]
        self.output_quants = self.model.output_quants[self.model_name]
        self.input_H = int(self.input_shapes[self.input_names[0]][1])
        self.input_W = int(self.input_shapes[self.input_names[0]][2])

        self.conf = float(conf)
        self.iou = float(iou)
        self.conf_thres_raw = -__import__("math").log(1 / self.conf - 1)  # sigmoid 反函数
        self.resize_type = 1
        self.strides = [8, 16, 32]
        self.anchor_sizes = [80, 40, 20]
        self.reg = 16
        import numpy as np
        self.np = np
        self.weights_static = np.arange(self.reg, dtype=np.float32)[np.newaxis, np.newaxis, :]
        self.infer_ms = 0.0

        try:
            kwargs = {}
            if priority:
                kwargs["priority"] = {self.model_name: priority}
            if bpu_cores:
                kwargs["bpu_cores"] = {self.model_name: list(bpu_cores)}
            if kwargs:
                self.model.set_scheduling_params(**kwargs)
        except Exception:
            pass

    def __call__(self, frame):
        np = self.np
        h, w = frame.shape[:2]
        t0 = time.monotonic()

        resize_img = self.preprocess.resized_image(frame, self.input_W, self.input_H,
                                                   self.resize_type)
        y, uv = self.preprocess.bgr_to_nv12_planes(resize_img)
        outputs = self.model.run({
            self.model_name: {self.input_names[0]: y, self.input_names[1]: uv}
        })[self.model_name]
        fp32 = self.postprocess.dequantize_outputs(outputs, self.output_quants)

        boxes_all, scores_all, ids_all = [], [], []
        for i in range(3):
            cls_key = self.output_names[2 * i]
            box_key = self.output_names[2 * i + 1]
            scores, ids, valid = self.postprocess.filter_classification(
                fp32[cls_key], self.conf_thres_raw)
            if not len(valid):
                continue
            boxes = self.postprocess.decode_boxes(
                fp32[box_key], valid, self.anchor_sizes[i], self.strides[i],
                self.weights_static)
            boxes_all.append(boxes)
            scores_all.append(scores)
            ids_all.append(ids)

        if not boxes_all:
            self.infer_ms = (time.monotonic() - t0) * 1000.0
            return []

        boxes = np.concatenate(boxes_all, axis=0)
        scores = np.concatenate(scores_all, axis=0)
        ids = np.concatenate(ids_all, axis=0)
        keep = self.postprocess.NMS(boxes, scores, ids, self.iou)
        keep = np.array(keep).reshape(-1)
        if not len(keep):
            self.infer_ms = (time.monotonic() - t0) * 1000.0
            return []
        xyxy = self.postprocess.scale_coords_back(
            boxes[keep], w, h, self.input_W, self.input_H, self.resize_type)

        dets = []
        for box, cls, score in zip(xyxy, ids[keep], scores[keep]):
            if int(cls) != PERSON_CLASS:
                continue
            x1, y1, x2, y2 = [float(v) for v in box]
            dets.append({"box": (x1, y1, x2, y2), "conf": float(score),
                         "cls": int(cls)})
        self.infer_ms = (time.monotonic() - t0) * 1000.0
        return dets


if __name__ == "__main__":
    # 板子上自测：python3 bpu_detector.py [图片]
    import cv2
    import numpy as np

    img_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "testdata", "cam-frame.jpg")
    frame = cv2.imdecode(np.fromfile(img_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    det = BpuYolo()
    det(frame)
    costs = []
    for _ in range(10):
        t = time.monotonic()
        out = det(frame)
        costs.append((time.monotonic() - t) * 1000.0)
    print("%s %dx%d  person=%d  min=%.1fms avg=%.1fms"
          % (os.path.basename(img_path), frame.shape[1], frame.shape[0], len(out),
             min(costs), sum(costs) / len(costs)))
    for d in out:
        print("  conf=%.2f box=%s" % (d["conf"], tuple(round(v, 1) for v in d["box"])))
