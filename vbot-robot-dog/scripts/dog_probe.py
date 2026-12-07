#!/usr/bin/env python3
"""在机器狗上跑：打印 collector 关键字段。"""
import json
import sys
import urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/api/state"
s = json.loads(urllib.request.urlopen(url, timeout=15).read())
for k in ("pose", "lidar_meta", "errors", "locomotion", "bms", "sm", "cam_meta"):
    print(k, "=", repr(s.get(k))[:400])
print("lidar_n =", len(s.get("lidar") or []))
print("det_n =", len(s.get("detections") or []))
print("left_len =", len(s.get("left") or b""), "right_len =", len(s.get("right") or b""))
