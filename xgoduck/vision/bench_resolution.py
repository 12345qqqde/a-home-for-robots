#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""量不同输入尺寸的检测耗时，决定鸭子该推多大的流。

    python3 bench_resolution.py [--image testdata/cam-frame.jpg] [--model models/yolov8n.onnx]

输出每个分辨率的最短/平均耗时与可达到的循环频率。
如果各档耗时差不多，说明瓶颈在模型前向本身（该上 BPU 了），不在缩放。
"""

import argparse
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = [(1920, 1080), (1280, 720), (960, 540), (640, 360), (480, 270)]


def load_module():
    spec = importlib.util.spec_from_file_location(
        "vf", os.path.join(HERE, "vision_follow.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=("dnn", "bpu"), default="dnn")
    ap.add_argument("--model", default=None)
    ap.add_argument("--image", default=os.path.join(HERE, "testdata", "cam-frame.jpg"))
    ap.add_argument("--repeat", type=int, default=3)
    args = ap.parse_args(argv)

    model = args.model or os.path.join(HERE, "models", "yolov8n.onnx")
    if args.backend == "dnn" and not os.path.isfile(model):
        print("找不到模型:", model)
        return 2
    if not os.path.isfile(args.image):
        print("找不到图片:", args.image)
        return 2

    import cv2
    import numpy as np

    vf = load_module()
    det = vf.build_detector(args.backend, args.model, 0.35)
    print("后端:", args.backend)
    data = np.fromfile(args.image, dtype=np.uint8)
    frame0 = cv2.imdecode(data, cv2.IMREAD_COLOR)
    h0, w0 = frame0.shape[:2]
    print("原图 %dx%d，模型输入 640" % (w0, h0))
    print("%-12s %10s %10s %8s %8s" % ("尺寸", "最短ms", "平均ms", "上限Hz", "框数"))
    rows = []
    for (w, h) in SIZES:
        img = cv2.resize(frame0, (w, h), interpolation=cv2.INTER_AREA)
        det(img)  # 预热
        costs = []
        dets = []
        for _ in range(max(1, args.repeat)):
            t = time.monotonic()
            dets = det(img)
            costs.append((time.monotonic() - t) * 1000.0)
        lo, avg = min(costs), sum(costs) / len(costs)
        rows.append((w, h, lo, avg))
        print("%-12s %10.1f %10.1f %8.1f %8d"
              % ("%dx%d" % (w, h), lo, avg, 1000.0 / max(1.0, avg), len(dets)))
    lo_all = min(r[2] for r in rows)
    print("\n最快一档 %.1f ms -> 上限 %.1f Hz" % (lo_all, 1000.0 / max(1.0, lo_all)))
    spread = max(r[3] for r in rows) / max(1e-6, min(r[3] for r in rows))
    if args.backend == "bpu":
        print("BPU 上各档接近：前向已不是瓶颈，固定开销（缩放+NV12）占主导，"
              "分辨率对帧率影响很小")
    elif spread < 1.3:
        print("各档耗时接近：瓶颈是模型前向本身，降分辨率没用，该上 BPU")
    else:
        print("耗时随分辨率明显变化：先降采集分辨率就能提速")
    return 0


if __name__ == "__main__":
    sys.exit(main())
