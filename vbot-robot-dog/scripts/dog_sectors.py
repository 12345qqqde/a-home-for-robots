#!/usr/bin/env python3
"""看一眼狗当前 8 扇区净空 + 位姿（走本机 8770 代理）。"""
import json
import math
import urllib.request

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
s = json.loads(op.open("http://127.0.0.1:8770/api/state", timeout=10).read())
lidar = s.get("lidar") or []
names = ["正前", "左前", "左", "左后", "正后", "右后", "右", "右前"]
out = []
for i in range(8):
    a0 = -math.pi / 8 + i * math.pi / 4
    a1 = a0 + math.pi / 4
    ds = [p[3] for p in lidar if -0.15 <= p[2] <= 0.60 and a0 <= math.atan2(p[1], p[0]) < a1]
    out.append(f"{names[i]}={min(ds):.2f}m" if ds else f"{names[i]}=—")
print("sectors:", "  ".join(out))
print("pose:", s.get("pose"))
print("loco:", s.get("locomotion"))
print("bms:", {k: s.get("bms", {}).get(k) for k in ("soc", "charging", "charge_state")})
