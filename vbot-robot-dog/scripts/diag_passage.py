# -*- coding: utf-8 -*-
"""诊断两件事：
1) 狗现在到底谁在动它 —— 采 30s 位姿轨迹 + 自主层状态（auto/external/raw/out）。
2) 点云结构 —— r 直方图 + 角度覆盖 + 自身回波环到底到多远（我的 0.52 遮罩是不是切小了）。
"""
import json
import math
import time
import urllib.request

BASE = "http://127.0.0.1:8766"
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path):
    return json.loads(op.open(BASE + path, timeout=12).read())


# ---------- 1) 位姿轨迹 ----------
print("--- 30s 位姿轨迹（谁在动它）---")
print("  t      x       y      yaw    posture  motion  action    auto  ext   raw   out          ext_cmd")
t0 = time.time()
rows = []
for i in range(11):
    s = get("/api/state")
    a = get("/api/auto")
    p = s.get("pose") or {}
    lo = s.get("locomotion") or {}
    row = (round(time.time() - t0, 1), p.get("x"), p.get("y"),
           math.degrees(p.get("yaw", 0)) if p.get("yaw") is not None else None,
           lo.get("posture"), lo.get("motion"), lo.get("current_action"),
           a.get("auto"), a.get("external"), a.get("raw_mode"),
           a.get("out"), a.get("ext_cmd"))
    rows.append(row)
    print("  %-5s %-7s %-7s %-7s %-8s %-7s %-9s %-5s %-5s %-5s %-12s %s" % row)
    if i < 10:
        time.sleep(3)

moved = 0.0
for i in range(1, len(rows)):
    if rows[i][1] is not None and rows[i - 1][1] is not None:
        moved += math.hypot(rows[i][1] - rows[i - 1][1], rows[i][2] - rows[i - 1][2])
print("30s 累计位移 = %.3f m" % moved)

# ---------- 2) 点云结构 ----------
s = get("/api/state")
pts = s.get("lidar") or []
meta = s.get("lidar_meta") or {}
print("\n--- 点云结构 ---")
print("kept=%d raw_points=%s stride=%s frame=%s"
      % (len(pts), meta.get("raw_points"), meta.get("stride"), meta.get("frame")))

rs = sorted(math.hypot(float(p[0]), float(p[1])) for p in pts)
print("r 分位: min=%.2f p10=%.2f p25=%.2f p50=%.2f p75=%.2f p90=%.2f max=%.2f"
      % (rs[0], rs[len(rs) // 10], rs[len(rs) // 4], rs[len(rs) // 2],
         rs[3 * len(rs) // 4], rs[9 * len(rs) // 10], rs[-1]))

print("\nr 直方图（0.05m 一格；看自身回波环到哪结束）:")
mx = 0
bins = {}
for r in rs:
    b = int(r / 0.05)
    bins[b] = bins.get(b, 0) + 1
    mx = max(mx, bins[b])
for b in sorted(bins):
    n = bins[b]
    if b * 0.05 > 1.6:
        continue
    print("  %.2f-%.2f  %-4d %s" % (b * 0.05, b * 0.05 + 0.05, n, "#" * (40 * n // mx)))

# 角度覆盖：每 30° 一格，看点数（判断是不是 360° 全扫）
print("\n角度覆盖（30° 一格）:")
for i in range(12):
    a0 = -math.pi + i * (math.pi / 6)
    a1 = a0 + math.pi / 6
    sel = [(float(p[0]), float(p[1])) for p in pts
           if a0 <= math.atan2(float(p[1]), float(p[0])) < a1]
    if not sel:
        print("  %+4d°~%+4d°  n=0" % (math.degrees(a0), math.degrees(a1)))
        continue
    rr = sorted(math.hypot(x, y) for x, y in sel)
    far = [r for r in rr if r > 0.62]
    print("  %+4d°~%+4d°  n=%-4d min=%.2f  r>0.62 的点=%d%s"
          % (math.degrees(a0), math.degrees(a1), len(sel), rr[0], len(far),
             ("  最远 %.2f" % far[-1]) if far else ""))

# 自身环判据：r 在 0.50~0.62 的点，角度分布是否铺满全周（铺满=自身；集中=真障碍）
ring = [(float(p[0]), float(p[1])) for p in pts
        if 0.50 <= math.hypot(float(p[0]), float(p[1])) <= 0.62]
angs = sorted(math.atan2(y, x) for x, y in ring)
print("\nr∈[0.50,0.62] 共 %d 点：" % len(ring))
if angs:
    gaps = [(angs[(i + 1) % len(angs)] - angs[i]) % (2 * math.pi)
            for i in range(len(angs))]
    gaps.sort()
    print("  角度铺满度：最大空隙 %.0f°，中位空隙 %.1f°（自身环应铺满；真障碍会集中成一小段）"
          % (math.degrees(gaps[-1]), math.degrees(gaps[len(gaps) // 2])))
    print("  r 范围 %.3f~%.3f" % (min(math.hypot(x, y) for x, y in ring),
                                 max(math.hypot(x, y) for x, y in ring)))
