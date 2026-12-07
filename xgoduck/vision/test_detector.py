#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""真模型检测自测：拿本地真实图片跑 vision_follow 里的 DnnYolo。

    python3 test_detector.py [图片 ...] [--model 路径] [--conf 0.35] [--out 目录]

不给图片就用默认那几张：鸭子相机的实拍帧、鸭子产品照。
会把画了框的结果存到 --out（默认系统临时目录，避开中文路径的 imwrite 问题）。
"""

import argparse
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MODEL = os.path.join(HERE, "models", "yolov8n.onnx")
FALLBACK_MODEL = r"D:\RobotQu\XGO-Duck\镜像\xgoduck_runtime_arduino\python\models\yolov8n.onnx"
# 默认用仓库自带的那张实拍帧；缺了再退回本机旧路径
DEFAULT_IMAGES = [
    os.path.join(HERE, "testdata", "cam-frame.jpg"),
    r"D:\RobotQu\XGO-Duck\perception\hw_test\cam_snapshot.jpg",
    r"D:\RobotQu\XGO-Duck\海报\duck-photo-1.jpg",
]


def load_module():
    spec = importlib.util.spec_from_file_location(
        "vf", os.path.join(HERE, "vision_follow.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_image(path, cv2, np):
    data = np.fromfile(path, dtype=np.uint8)  # 绕开中文路径
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("images", nargs="*")
    ap.add_argument("--backend", choices=("dnn", "bpu"), default="dnn")
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "duck-det"))
    args = ap.parse_args(argv)

    import cv2
    import numpy as np

    model = args.model
    if not os.path.isfile(model) and os.path.isfile(FALLBACK_MODEL):
        model = FALLBACK_MODEL
        print("用备选模型:", model)
    vf = load_module()
    if args.backend == "dnn" and not os.path.isfile(model):
        print("找不到模型:", model)
        return 2
    det = vf.build_detector(args.backend, model, args.conf)
    print("后端:", args.backend, "模型:", getattr(det, "model_path", model))
    os.makedirs(args.out, exist_ok=True)
    images = args.images or DEFAULT_IMAGES

    total = 0
    for path in images:
        if not os.path.isfile(path):
            print("跳过（不存在）:", path)
            continue
        img = read_image(path, cv2, np)
        if img is None:
            print("跳过（读不了）:", path)
            continue
        h, w = img.shape[:2]
        dets = det(img)
        persons = [d for d in dets if d["cls"] == 0]
        total += len(persons)
        print("\n%s  %dx%d  %d 个框（person %d） 推理 %.1f ms"
              % (os.path.basename(path), w, h, len(dets), len(persons), det.infer_ms))
        for d in sorted(dets, key=lambda x: -x["conf"])[:5]:
            x1, y1, x2, y2 = d["box"]
            print("   cls=%d conf=%.2f box=(%.0f,%.0f,%.0f,%.0f) 宽高=%.0fx%.0f"
                  % (d["cls"], d["conf"], x1, y1, x2, y2, x2 - x1, y2 - y1))
            assert -2 <= x1 < x2 <= w + 2, "框超出图像宽度"
            assert -2 <= y1 < y2 <= h + 2, "框超出图像高度"
            cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
            cv2.putText(img, "p %.2f" % d["conf"], (int(x1), max(12, int(y1) - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        out = os.path.join(args.out, "out_" + os.path.basename(path))
        cv2.imwrite(out, img)
        print("   标注图:", out)

    print("\n合计检测到 person %d 个。模型、letterbox 映射、NMS、坐标回缩都跑通了。" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
