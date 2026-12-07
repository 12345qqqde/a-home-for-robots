# -*- coding: utf-8 -*-
"""看一眼狗现在四周到底堵在哪：12 扇区净空 + 各方位槽宽剖面 + 最近障碍分布。

走 8766（dog_node），不用旧 8770 代理。
自身回波遮罩：r < SELF_R（实测 900 点里 r<0.52 全是狗自己的头和腿）。
"""
import json
import math
import sys
import urllib.request

BASE = "http://127.0.0.1:8766"
# 自身回波遮罩半径。实测依据：diag_passage.py 的 r 直方图里 0.25~0.55m 是
# 狗自己的头和腿（0.50~0.62 环有 145° 空隙 → 那圈不是自身环，是障碍）。
# 机身站立长度 0.613m（官方），雷达在机身内的偏移厂家没给，所以取 0.55：
# 超过 0.55 的点才当世界。
SELF_R = 0.55
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path):
    return json.loads(op.open(BASE + path, timeout=12).read())


s = get("/api/state")
pts = s.get("lidar") or []
pose = s.get("pose") or {}
loco = s.get("locomotion") or {}
print("pose x=%.3f y=%.3f yaw=%.1f°  posture=%s motion=%s action=%s"
      % (pose.get("x", 0), pose.get("y", 0), math.degrees(pose.get("yaw", 0)),
         loco.get("posture"), loco.get("motion"), loco.get("current_action")))
print("lidar raw=%s  meta=%s" % (len(pts), s.get("lidar_meta")))

# 去掉自身回波
body = []
for p in pts:
    x, y = float(p[0]), float(p[1])
    r = math.hypot(x, y)
    if r < SELF_R:
        continue
    body.append((x, y, r, math.atan2(y, x)))
print("自身遮罩后剩 %d 点（遮掉 %d）" % (len(body), len(pts) - len(body)))

# 12 扇区（30° 一格）
print("\n--- 12 扇区净空（机身系，0°=正前，左为正）---")
NAMES = ["正前", "左前", "左前", "左", "左", "左后", "左后", "正后",
         "右后", "右后", "右", "右", "右前", "右前", "右前", "正前"]
for i in range(12):
    a0 = -math.pi + i * (math.pi / 6)
    a1 = a0 + math.pi / 6
    ds = sorted(r for _, _, r, a in body if a0 <= a < a1)
    nm = NAMES[i] if i < len(NAMES) else "?"
    if not ds:
        print("  %3d°~%3d° %-4s —（无回波）" % (math.degrees(a0), math.degrees(a1), nm))
    else:
        print("  %3d°~%3d° %-4s min=%.2f p10=%.2f n=%d"
              % (math.degrees(a0), math.degrees(a1), nm, ds[0],
                 ds[len(ds) // 10], len(ds)))


def slot_profile(heading, lons):
    """沿 heading 方向，在若干纵深切片上量「左最近 - 右最近」槽宽。

    细杆围栏（椅子腿）用单点净空会把缝判死，槽宽才是对的做法。
    某一侧在 ±LAT_WIN 内没有回波 = 那侧开阔到窗口边缘（不是「没数据」），
    所以按 LAT_WIN 记 —— 否则完全开阔的方向会被误读成未知。
    返回 [(lon, 槽宽, 左, 右, 槽心)]。
    """
    LAT_WIN = 0.60
    ch, sh = math.cos(heading), math.sin(heading)
    out = []
    for lon in lons:
        left, right = [], []
        for x, y, r, _ in body:
            lon_p = x * ch + y * sh
            lat_p = -x * sh + y * ch
            if abs(lon_p - lon) > 0.12:
                continue
            if abs(lat_p) > LAT_WIN:
                continue
            (left if lat_p > 0 else right).append(abs(lat_p))
        l = min(left) if left else LAT_WIN
        rr = min(right) if right else LAT_WIN
        out.append((lon, l + rr, l, rr, (l - rr) / 2.0))
    return out


def corridor_depth(heading, half):
    """沿 heading 能走多深：|lat| < half 内第一个回波的距离。

    这是「能不能朝这个方向走」最直接的量 —— 不需要槽宽假设。
    无回波 = 至少 FREE_MAX（视野内无阻）。
    """
    FREE_MAX = 6.0
    ch, sh = math.cos(heading), math.sin(heading)
    best = FREE_MAX
    for x, y, r, _ in body:
        lon_p = x * ch + y * sh
        lat_p = -x * sh + y * ch
        if lon_p < 0.3 or abs(lat_p) > half:
            continue
        if lon_p < best:
            best = lon_p
    return best


# 狗身半宽 0.1695m（官方 339mm 宽）；留 5cm 余量 → 走的时候按 0.22 判
HALF_BODY = 0.1695
HALF_WALK = HALF_BODY + 0.05

print("\n--- 各方位可走深度（|lat|<%.2fm 内第一个回波；≥2.0m 才算真出口）---" % HALF_WALK)
depths = []
for deg in range(-180, 180, 10):
    h = math.radians(deg)
    d = corridor_depth(h, HALF_WALK)
    depths.append((d, deg))
    bar = "#" * int(min(d, 6.0) / 6.0 * 30)
    print("  %+4d°  深度 %.2fm  %s" % (deg, d, bar))

depths.sort(reverse=True)
print("\n--- 最深的 6 个方位 ---")
for d, deg in depths[:6]:
    print("  %+4d°  %.2fm" % (deg, d))

print("\n--- 各方位槽宽剖面（0.6/0.8/1.0/1.2m 纵深切片）---")
print("  机身半宽 0.1695m → 槽宽需 > 0.34 才过得去（贴边 0.37 已是极限）")
best = []
for deg in range(-180, 180, 10):
    h = math.radians(deg)
    prof = slot_profile(h, [0.6, 0.8, 1.0, 1.2])
    widths = [w for _, w, _, _, _ in prof]
    ok = all(w > 0.36 for w in widths)
    best.append((min(widths), deg, prof, ok))
    tag = "PASS" if ok else "    "
    cells = "  ".join("%.2f@%.1f(c%+.2f)" % (w, lon, c)
                      for lon, w, _, _, c in prof)
    print("  %+4d° %s  %s" % (deg, tag, cells))

best.sort(key=lambda t: -t[0])
print("\n--- 最宽的 6 个方位（按最窄切片排序）---")
for wmin, deg, prof, ok in best[:6]:
    print("  %+4d° 最窄槽 %.2fm  %s" % (deg, wmin, "PASS" if ok else ""))

# 全周最近障碍
if body:
    rmin = min(body, key=lambda t: t[2])
    print("\n全周最近障碍: r=%.2fm 方位=%+.0f°  (x=%.2f y=%.2f)"
          % (rmin[2], math.degrees(rmin[3]), rmin[0], rmin[1]))

a = get("/api/auto")
print("\n--- 自主层 ---")
print("auto=%s external=%s raw_mode=%s ticks_l0=%s ticks_l1=%s hz_l1=%s"
      % (a.get("auto"), a.get("external"), a.get("raw_mode"),
         a.get("ticks_l0"), a.get("ticks_l1"), a.get("hz_l1")))
print("explored=%s%% cells_free=%s cells_occ=%s frontiers=%s path_m=%s"
      % (a.get("explored_pct"), a.get("cells_free"), a.get("cells_occ"),
         a.get("frontiers"), a.get("path_m")))
print("block=%s" % json.dumps(a.get("block"), ensure_ascii=False))
print("goal=%s goal_src=%s err=%s front=%s" % (a.get("goal"), a.get("goal_src"),
                                                a.get("err"), a.get("front")))
print("recover=%s recover_last=%s stalled=%s stall_hold_left=%s"
      % (a.get("recover"), a.get("recover_last"), a.get("recover_stalled"),
         a.get("stall_hold_left")))
print("real_obs=%s" % json.dumps(a.get("real_obs"), ensure_ascii=False))
