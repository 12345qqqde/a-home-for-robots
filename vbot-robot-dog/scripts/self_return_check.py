#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""近距离点到底是障碍还是狗自己的身体？按距离/高度分桶统计。"""
import json
import math
import urllib.request
from collections import Counter

b = json.load(urllib.request.urlopen("http://127.0.0.1:8766/api/brief", timeout=15))
lid = b.get("lidar") or []
print("n", len(lid))
buckets = Counter()
for p in lid:
    d = p[3]
    k = ("<0.20" if d < 0.20 else "0.20-0.30" if d < 0.30 else
         "0.30-0.45" if d < 0.45 else "0.45-0.70" if d < 0.70 else
         "0.70-1.5" if d < 1.5 else ">=1.5")
    buckets[k] += 1
for k in ("<0.20", "0.20-0.30", "0.30-0.45", "0.45-0.70", "0.70-1.5", ">=1.5"):
    print("  %-10s %d" % (k, buckets[k]))

near = [p for p in lid if p[3] < 0.45]
if near:
    ang = Counter(int(math.degrees(math.atan2(p[1], p[0])) // 15) * 15 for p in near)
    print("近点(<0.45m)按方位分布:", dict(sorted(ang.items())))
    print("近点 z 分布:", sorted(Counter(round(p[2], 1) for p in near).items()))

# 去掉自反射后，8 扇区还剩什么
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "robot_dog", "robot_dog"))
import dog_patrol as DP
for r in (0.0, 0.25, 0.30, 0.35, 0.45):
    f = [p for p in lid if p[3] >= r]
    sec = DP.sector_clearance(f)
    print("自过滤半径 %.2fm → 剩 %3d 点  扇区 %s" % (
        r, len(f), ["无点" if x is None else round(x, 2) for x in sec]))