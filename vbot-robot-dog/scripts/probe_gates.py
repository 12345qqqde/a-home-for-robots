# -*- coding: utf-8 -*-
"""诊断：L0 的 front / panic 闸到底被谁触发。

复现 autonomy_core._tick_l0 的判据（官方几何 half_w=0.1695），
列出触发点的 d / x / y / 方位，以及自身模型学到了什么。
"""
import json
import math
import urllib.request

SELF_HARD_R = 0.20
PANIC_D = 0.40
FRONT_STOP_D = 0.75
HALF_W = 0.1695
NEAR_R = 1.20
SELF_R = 0.52


def get(p, t=8):
    with urllib.request.urlopen("http://127.0.0.1:8766" + p, timeout=t) as r:
        return json.loads(r.read().decode("utf-8"))


s = get("/api/state")
a = get("/api/auto")
pts = s.get("lidar") or []
print("lidar_n=%d  pose=%s" % (len(pts), s.get("pose")))
print("loco=%s" % (s.get("locomotion"),))
sm = a.get("geom") or {}
print("\n=== 自身模型（/api/auto.geom）===")
print(json.dumps(sm, ensure_ascii=False, indent=1)[:1200])

front, panic, near = [], [], []
for p in pts:
    if not isinstance(p, (list, tuple)) or len(p) < 2:
        continue
    x, y = float(p[0]), float(p[1])
    d = math.hypot(x, y)
    if not (0.0 < d < 30.0):
        continue
    ang = math.degrees(math.atan2(y, x))
    if d < SELF_HARD_R:
        continue
    if d < PANIC_D and abs(y) < HALF_W and x > -0.05:
        panic.append((d, x, y, ang))
    if x / d > 0.9239:
        front.append((d, x, y, ang))
    if SELF_R < d < NEAR_R:
        near.append((d, ang))

panic.sort()
front.sort()
print("\n=== panic 触发点（d<%.2f 且 |y|<%.4f 且 x>-0.05）共 %d ==="
      % (PANIC_D, HALF_W, len(panic)))
for d, x, y, ang in panic[:20]:
    print("  d=%.3f x=%+.3f y=%+.3f 方位=%+7.1f°" % (d, x, y, ang))

print("\n=== front 锥（±22.5°）最近 15 点，共 %d ===" % len(front))
for d, x, y, ang in front[:15]:
    print("  d=%.3f x=%+.3f y=%+.3f 方位=%+7.1f°" % (d, x, y, ang))
if front:
    print("  front_min=%.3f  (FRONT_STOP_D=%.2f) → %s"
          % (front[0][0], FRONT_STOP_D,
             "拦" if front[0][0] < FRONT_STOP_D else "放"))

print("\n=== 近场斥力源（SELF_R<d<NEAR_R）%d 点，最近 10 ===" % len(near))
for d, ang in sorted(near)[:10]:
    print("  d=%.3f 方位=%+7.1f°" % (d, ang))

# 前方 ±45° 内各距离层的点数：判断是"一条腿"还是"一面墙"
print("\n=== 正前 ±45° 距离直方图 ===")
hist = {}
for p in pts:
    if not isinstance(p, (list, tuple)) or len(p) < 2:
        continue
    x, y = float(p[0]), float(p[1])
    d = math.hypot(x, y)
    if d > 1.5 or d < 0.05:
        continue
    if abs(math.degrees(math.atan2(y, x))) > 45:
        continue
    k = int(d * 20) / 20.0
    hist[k] = hist.get(k, 0) + 1
for k in sorted(hist):
    print("  %.2f-%.2fm  %3d %s" % (k, k + 0.05, hist[k], "#" * min(40, hist[k])))
