#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对账：本地导航算的净空 vs 安全监督算的净空，为什么一个说 8m 一个说 0.22m。"""
import json
import math
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "robot_dog", "robot_dog"))
import dog_nav as DN
import dog_patrol as DP

b = json.load(urllib.request.urlopen("http://127.0.0.1:8766/api/brief", timeout=15))
lid = b.get("lidar") or []
print("lidar_n", len(lid), "age", (b.get("age_s") or {}).get("lidar"),
      "posture", (b.get("locomotion") or {}).get("posture"))
if not lid:
    sys.exit("no lidar")

sec = DP.sector_clearance(lid)
print("8扇区(安全监督用, z[-0.15,0.60]):",
      ["无点" if x is None else round(x, 2) for x in sec])

prof = DN.clearance_profile(lid)
sm = DN._min_filter_ring(prof, DN.GAP_SMOOTH)
print("72格剖面(导航用) 每15°抽样：")
for i in range(0, 72, 3):
    ang = -180 + i * 5
    print("   %+4d°  raw=%.2f  smooth=%.2f" % (ang, prof[i], sm[i]))

empty = sum(1 for v in prof if v >= DN.GAP_MAX - 1e-6)
print("空 bin 数(被当成 8m 空地):", empty, "/72")

bg = DN.best_gap(lid)
print("best_gap:", bg)
act = DN.gap_action(lid, 1.2, 0.8, None, None)
print("gap_action:", act)

# 最近点原始分布
near = sorted(lid, key=lambda p: p[3])[:12]
print("最近12个点 [x,y,z,d]:")
for p in near:
    print("   ", p, " 方位%.0f°" % math.degrees(math.atan2(p[1], p[0])))

zs = [p[2] for p in lid]
print("z 范围 %.2f..%.2f" % (min(zs), max(zs)))
in_sec = sum(1 for p in lid if -0.15 <= p[2] <= 0.60)
in_nav = sum(1 for p in lid if -0.30 <= p[2] <= 0.90)
print("落在安全带内的点 %d，落在导航带内的点 %d" % (in_sec, in_nav))