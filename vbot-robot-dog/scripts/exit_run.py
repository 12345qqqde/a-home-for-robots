# -*- coding: utf-8 -*-
"""exit_run.py v3 —— 走廊法找口子：不再用弦宽猜，直接量「狗能不能过」。

v2 的教训：开带两侧格距离 0.59m 差 0.01 卡在 0.6 阈值外；弦宽公式
2·d·sin(Δ/2) 对斜墙完全不准。v3 对每个候选方向算走廊：
  lon 切片 0.2m 一格，每片横向净空 = 该片内最近 |lat|；
  净空 ≥ half_w+margin 的最深 lon = 可推进深度。
选深度最大的方向走。腿回波（r<0.5 且 |角|>55°）先遮掉。
"""
import json
import math
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8766"
LOG = open(r"D:\视觉抓取\inspect\exit_run.log", "a", encoding="utf-8")
DOG_HW = 0.1695  # 官方 STANDING_W/2


def log(msg):
    LOG.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    LOG.flush()


def get(path, timeout=8):
    return json.load(urllib.request.urlopen(BASE + path, timeout=timeout))


def post(path, body, timeout=8):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def wait_api(tries=40):
    for i in range(tries):
        try:
            get("/api/health", 4)
            return True
        except Exception:
            time.sleep(1.5)
    return False


def snap():
    s = get("/api/state")
    lid = s["lidar"]
    if isinstance(lid, str):
        lid = json.loads(lid)
    pts = lid if isinstance(lid, list) else (lid.get("pts") or [])
    return pts, s.get("pose") or {}


def masked(pts):
    out = []
    for p in pts:
        a = math.degrees(math.atan2(p[1], p[0]))
        r = math.hypot(p[0], p[1])
        if r < 0.5 and abs(a) > 55:
            continue
        out.append(p)
    return out


def corridor_depth(pts, heading_deg, need_hw, max_lon=2.0, slice_w=0.2, sweep_deg=30.0):
    """沿 heading_deg 方向，狗（半宽 need_hw）能推进多深。
    返回 (depth, tightest)——最深 lon 与全程最紧的横向净空。"""
    h = math.radians(heading_deg)
    c, s_ = math.cos(h), math.sin(h)
    lons, lats = [], []
    for p in pts:
        r = math.hypot(p[0], p[1])
        if r < 0.18:  # 盲区
            continue
        a = math.degrees(math.atan2(p[1], p[0]))
        da = (a - heading_deg + 540) % 360 - 180
        if abs(da) > sweep_deg:
            continue
        lon = p[0] * c + p[1] * s_
        lat = -p[0] * s_ + p[1] * c
        lons.append(lon)
        lats.append(lat)
    depth = 0.0
    tightest = 9.9
    lo = 0.2
    while lo < max_lon:
        band = [abs(la) for ln, la in zip(lons, lats) if lo <= ln < lo + slice_w]
        clear = min(band) if band else 9.9
        tightest = min(tightest, clear)
        if clear < need_hw:
            break
        depth = lo + slice_w
        lo += slice_w
    return round(depth, 2), round(tightest, 2)


def find_runs(pts, wall_d=1.5, min_deg=6):
    bins = {}
    for p in masked(pts):
        a = round(math.degrees(math.atan2(p[1], p[0])))
        r = math.hypot(p[0], p[1])
        if a not in bins or r < bins[a]:
            bins[a] = r
    if not bins:
        return []
    angs = sorted(bins)
    runs, cur = [], []
    for b in angs + [angs[0] + 360]:
        if b in bins and bins[b] > wall_d:
            cur.append(b)
        else:
            if len(cur) >= min_deg:
                runs.append(cur)
            cur = []
    out = []
    for run in runs:
        a0, a1 = run[0], run[-1]
        if a1 - a0 > 180:
            run = sorted(a - 360 if a > 180 else a for a in run)
            a0, a1 = run[0], run[-1]
        bearing = (a0 + a1) / 2.0
        if bearing > 180:
            bearing -= 360
        out.append((bearing, a1 - a0 + 1))
    return out


def pick_dir(pts, margin=0.06):
    """返回 (bearing, depth, tightest)：走廊最深方向。
    走廊必须量遮腿后的点——腿是狗自己，不挡狗自己。"""
    mpts = masked(pts)
    best = None
    for bearing, wdeg in find_runs(pts):
        d, t = corridor_depth(mpts, bearing, DOG_HW + margin)
        cand = (bearing, d, t, wdeg)
        if best is None or d > best[1]:
            best = cand
    if best is None or best[1] < 1.0:
        return None
    return best[0], best[1], best[2], best[3]


def wrap180(a):
    return (a + 540) % 360 - 180


def front_min(pts, half_deg=22.5, dmax=2.5):
    m = dmax
    for p in pts:
        a = math.degrees(math.atan2(p[1], p[0]))
        if abs(a) <= half_deg:
            r = math.hypot(p[0], p[1])
            if 0.18 < r < m:
                m = r
    return m


def main():
    log("=== exit_run v3 start ===")
    if not wait_api():
        print("FAIL: dog api unreachable")
        return 1
    pts, pose = snap()
    yaw = math.degrees(pose.get("yaw", 0))
    pick = pick_dir(pts)
    if pick is None:
        print("FAIL: no passable corridor (depth>=1.0m)")
        log("v3 no corridor yaw=%.1f" % yaw)
        return 2
    bearing, depth, tight, wdeg = pick
    tgt_world = wrap180(yaw + bearing)
    print("yaw=%.0f  corridor: bearing=%+.1fdeg  width=%ddeg  walkable=%.2fm  tightest_clear=%.2fm"
          % (yaw, bearing, wdeg, depth, tight))
    print("world target=%.1fdeg  (need half-width %.3fm)" % (tgt_world, DOG_HW))
    log("v3 yaw=%.1f bearing=%.1f w=%d depth=%.2f tight=%.2f tgt=%.1f"
        % (yaw, bearing, wdeg, depth, tight, tgt_world))

    # ---- Phase A: rotate to world target ----
    t_end = time.time() + 40
    last_yaw = yaw
    moved = 0.0
    stall = 0
    while time.time() < t_end:
        pts, pose = snap()
        yaw = math.degrees(pose.get("yaw", 0))
        dy = wrap180(yaw - last_yaw)
        moved += abs(dy)
        last_yaw = yaw
        err = wrap180(tgt_world - yaw)
        if abs(err) <= 8.0:
            post("/api/vel", {"vx": 0.0, "wz": 0.0, "override_charge": True})
            print("aligned err=%.1fdeg (rotated %.0fdeg)" % (err, moved))
            log("aligned err=%.1f moved=%.1f" % (err, moved))
            break
        wz = max(-0.5, min(0.5, err * 0.025))
        post("/api/vel", {"vx": 0.0, "wz": round(wz, 3), "override_charge": True})
        log("rot yaw=%.1f err=%.1f wz=%.3f" % (yaw, err, wz))
        if moved < 3.0:
            stall += 1
            if stall >= 20:
                post("/api/vel/stop", {})
                print("ABORT: rotation stalled 6s (moved %.1fdeg)" % moved)
                log("rot stall moved=%.1f" % moved)
                return 8
        else:
            stall = 0
        time.sleep(0.3)
    else:
        post("/api/vel/stop", {})
        print("TIMEOUT align (40s)")
        log("align timeout")
        return 4

    # ---- Phase B: walk the corridor ----
    t_end = time.time() + 45
    start = (pose.get("x", 0), pose.get("y", 0))
    last_pos = start
    stuck = 0
    while time.time() < t_end:
        pts, pose = snap()
        x, y = pose.get("x", 0), pose.get("y", 0)
        yaw = math.degrees(pose.get("yaw", 0))
        trav = math.hypot(x - start[0], y - start[1])
        fm = front_min(pts)
        d, t = corridor_depth(masked(pts), 0.0, DOG_HW + 0.06, max_lon=1.6)
        log("walk trav=%.2f front=%.2f corridor=%.2f tight=%.2f yaw=%.1f" % (trav, fm, d, t, yaw))
        if fm < 0.42:
            post("/api/vel/stop", {})
            print("STOP: front %.2fm (trav %.2fm corridor %.2fm)" % (fm, trav, d))
            log("front stop fm=%.2f trav=%.2f" % (fm, trav))
            return 5
        if trav >= 1.2 and fm > 1.2:
            post("/api/vel/stop", {})
            print("ESCAPED: trav=%.2fm front=%.2fm" % (trav, fm))
            log("escaped trav=%.2f front=%.2f" % (trav, fm))
            return 0
        if math.hypot(x - last_pos[0], y - last_pos[1]) < 0.012:
            stuck += 1
        else:
            stuck = 0
        last_pos = (x, y)
        if stuck >= 12:
            post("/api/vel/stop", {})
            print("STOP: no progress 3.6s (trav %.2fm front %.2fm)" % (trav, fm))
            log("stuck trav=%.2f fm=%.2f" % (trav, fm))
            return 6
        err = wrap180(tgt_world - yaw)
        wz = max(-0.22, min(0.22, err * 0.012))
        post("/api/vel", {"vx": 0.15, "wz": round(wz, 3), "override_charge": True})
        time.sleep(0.3)
    post("/api/vel/stop", {})
    print("TIMEOUT walk")
    log("walk timeout")
    return 7


if __name__ == "__main__":
    rc = main()
    print("exit rc=%d" % rc)
    sys.exit(rc)
