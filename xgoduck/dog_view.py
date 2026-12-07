#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""读取机器狗（S600 Vbot）的视觉输出，生成一句可播报的描述。

用法：
    python3 dog_view.py              # 取 /api/gs.jpg 并描述（最后一行是播报文案）
    python3 dog_view.py --raw        # 只输出 JSON
    python3 dog_view.py --source /api/stereo.jpg

说明：
    狗的画面是仿真渲染（3D / 双目视角），通用 YOLO 常为 0 目标；
    检测不到目标时，改用 /api/state 的射线与扇区数据描述空间关系。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

DOG = os.environ.get("DOG_BASE") or ("http://%s:8765" % os.environ.get("DOG_HOST", "172.20.10.10"))
SAVE = "/tmp/dog_view_latest.jpg"
VISION_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vision")


def fetch(path, timeout=8):
    data = urllib.request.urlopen(DOG + path, timeout=timeout).read()
    if not data.startswith(b"\xff\xd8"):
        raise RuntimeError("不是 JPEG: %r" % data[:8])
    with open(SAVE, "wb") as fh:
        fh.write(data)
    return SAVE, len(data)


def read_state(timeout=6):
    return json.loads(urllib.request.urlopen(DOG + "/api/state", timeout=timeout).read().decode())


def describe_state(st):
    """用射线/扇区描述空间关系（不依赖像素）。"""
    parts = []
    rays = [r.get("d") for r in (st.get("rays") or [])
            if isinstance(r.get("d"), (int, float))]
    if rays:
        near = min(rays)
        parts.append("最近障碍 %.2f 米" % near)
    sec = {k: v for k, v in (st.get("sectors") or {}).items()
           if isinstance(v, (int, float)) and k != "n_points"}
    if sec:
        wide = max(sec, key=sec.get)
        narrow = min(sec, key=sec.get)
        cn = {"far_left": "最左", "left": "左边", "center": "正前",
              "right": "右边", "far_right": "最右"}
        if sec[wide] - sec[narrow] > 0.05:
            parts.append("%s比较空，%s比较窄" % (cn.get(wide, wide), cn.get(narrow, narrow)))
    pose = st.get("pose") or {}
    if isinstance(pose.get("x"), (int, float)):
        parts.append("位置 (%.2f, %.2f)" % (pose["x"], pose["y"]))
    if st.get("phase"):
        parts.append("阶段 %s" % st["phase"])
    return "，".join(parts)


def try_detect(image_path):
    """板载 BPU 检测；任何依赖缺失都返回 None。"""
    try:
        sys.path.insert(0, VISION_DIR)
        import cv2  # noqa: F401
        from bpu_detector import BpuYolo
        import cv2
        im = cv2.imread(image_path)
        if im is None:
            return None
        det = BpuYolo()
        dets = det(im)
        return dets
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="/api/gs.jpg")
    ap.add_argument("--raw", action="store_true")
    args = ap.parse_args(argv)

    out = {"ok": False, "image": None, "bytes": 0, "detections": [], "summary": ""}
    try:
        path, size = fetch(args.source)
        out.update(ok=True, image=path, bytes=size)
    except Exception as exc:  # noqa: BLE001
        out["summary"] = "小狗的眼睛没取到画面，%s。" % str(exc)[:40]
        print(json.dumps(out, ensure_ascii=False) if args.raw else out["summary"])
        return 1

    dets = try_detect(path) or []
    out["detections"] = [{"cls": d.get("cls"), "conf": round(float(d.get("conf", 0)), 2)}
                         for d in dets[:10]]

    if dets:
        top = max(dets, key=lambda d: d.get("conf", 0))
        out["summary"] = "小狗看到 %d 个目标，最明显的置信度 %.2f。" % (len(dets), top.get("conf", 0))
    else:
        try:
            st = read_state()
            desc = describe_state(st)
        except Exception as exc:  # noqa: BLE001
            desc = "画面拿到了但读不到感知数据（%s）" % str(exc)[:30]
        out["summary"] = "小狗看到的是仿真场景，没识别出明显目标；它自己报告：" + desc + "。"

    if args.raw:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(out["summary"])
    return 0


if __name__ == "__main__":
    sys.exit(main())