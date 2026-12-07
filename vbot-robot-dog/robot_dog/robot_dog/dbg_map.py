# -*- coding: utf-8 -*-
"""dbg_map.py —— 排查 OccupancyMap.update 计入 0 格的问题。"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dog_map as D

m = D.OccupancyMap(res=0.05, size_m=26.0)
print("n=", m.n, "dtype", m.grid.dtype, "shape", m.grid.shape,
      "contig", m.grid.flags["C_CONTIGUOUS"])
scan = []
for k in range(360):
    ang = -math.pi + 2 * math.pi * k / 360
    dx, dy = math.cos(ang), math.sin(ang)
    best = 3.0
    scan.append([dx * best, dy * best, 0.0, best])
cnt = m.update({"x": -6.0, "y": -4.0, "yaw": 0.0}, scan)
print("update returned", cnt)
print("grid min/max/meanabs", float(m.grid.min()), float(m.grid.max()),
      float(np.abs(m.grid).mean()))
print("known", int(m.known().sum()), "occ", int((m.grid > D.OCC_TH).sum()),
      "free", int((m.grid < D.FREE_TH).sum()))

# 直接验证 ravel 视图写入
g = np.zeros((4, 4))
flat = g.ravel()
np.add.at(flat, np.array([1, 2, 3]), 1.0)
print("ravel-view test (should be 3):", float(g.sum()))

# 复现 update 内部：检查 step 抽样
pts = scan[:900]
step = max(1, len(pts) // 900)
print("pts", len(pts), "step", step, "sample0", pts[::step][0])
