#!/usr/bin/env python3
"""在机器狗上跑：汇总 dog_collector /api/state 的关键字段。"""
import json
import sys
import urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8766/api/state"
s = json.loads(urllib.request.urlopen(url, timeout=15).read())
print("pose:", s.get("pose"))
print("lidar_n:", len(s.get("lidar") or []), "lidar_meta:", s.get("lidar_meta"))
print("errors:", s.get("errors"))
lo = (s.get("locomotion") or {}).get("raw", "") or ""
print("loco_tail:", " | ".join(lo.splitlines()[-10:]))
sv = (s.get("servo") or {}).get("raw", "") or ""
print("servo_tail:", " | ".join(sv.splitlines()[-6:]))
sm = (s.get("sm") or {}).get("raw", "") or ""
print("sm_tail:", " | ".join(sm.splitlines()[-8:]))
print("det_n:", len(s.get("detections") or []))
print("cam_meta:", s.get("cam_meta"))
print("left_len:", len(s.get("left") or []), "right_len:", len(s.get("right") or []))
