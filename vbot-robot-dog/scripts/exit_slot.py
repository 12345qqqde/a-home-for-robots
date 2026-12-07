# -*- coding: utf-8 -*-
"""exit_slot.py v2 —— 自动找槽 + 穿缝。

v1 教训（23:16 实跑）：
  - 前腿摆动回波 r=0.18 在 ±15° 没遮 → 自杀停机（当时 slot=9.9 前方全空）
  - yaw 修正项在步态行进中把狗往回拽（err=28° → wz=-0.28 打架）
  - 槽方位硬编码 +32：狗被厂商转过后失效
v2 对策：
  - 行走中遮 r<0.45 全角度（近区全是自体/腿/脚），前停线抬到 0.50
  - yaw 项只在 |err|>20° 才动、clamp ±0.08
  - 每轮先全周扫描找最宽槽（≥0.36m 才算口子），对准后直穿
"""
import json
import math
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8766"
LOG = open(r"D:\视觉抓取\inspect\exit_slot.log", "a", encoding="utf-8")
DOG_HW = 0.1695
NEED_SLOT = 0.36
WALK_MASK_R = 0.45
FRONT_STOP = 0.50


def log(msg):
    LOG.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    LOG.flush()


def get(path, timeout=8):
    return json.load(urllib.request.urlopen(BASE + path, timeout=timeout))


def post(path, body, timeout=8):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def snap():
    s = get("/api/state")
    lid = s["lidar"]
    if isinstance(lid, str):
        lid = json.loads(lid)
    pts = lid if isinstance(lid, list) else (lid.get("pts") or [])
    return pts, s.get("pose") or {}


def wrap180(a):
    return (a + 540) % 360 - 180


def walk_masked(pts):
    """行走态遮蔽：r<0.45 全角度都是自体（v1 的腿摆动教训）。"""
    return [p for p in pts if math.hypot(p[0], p[1]) >= WALK_MASK_R]


def slot_profile(pts, heading_deg, lon_lo=0.5, lon_hi=1.1, half_fov=40):
    """heading 前方纵向切片的槽：每 0.2m 一片，槽=左最近障碍-右最近障碍。
    返回 (worst_w, center_at_worst, depth_m)。"""
    h = math.radians(heading_deg)
    c, s_ = math.cos(h), math.sin(h)
    slices = {}
    for p in pts:
        r = math.hypot(p[0], p[1])
        a = math.degrees(math.atan2(p[1], p[0]))
        da = (a - heading_deg + 540) % 360 - 180
        if abs(da) > half_fov:
            continue
        lon = p[0] * c + p[1] * s_
        lat = -p[0] * s_ + p[1] * c
        k = round(lon * 5) / 5
        slices.setdefault(k, []).append(lat)
    worst_w, cen = 9.9, 0.0
    depth = 0.0
    for k in sorted(slices):
        if k < lon_lo or k > lon_hi:
            continue
        lats = slices[k]
        lobs = min([l for l in lats if l > 0.02], default=9.9)
        robs = max([l for l in lats if l < -0.02], default=-9.9)
        w = lobs - robs
        if w < worst_w:
            worst_w, cen = w, (lobs + robs) / 2
        if w >= NEED_SLOT:
            depth = k + 0.2
    return round(worst_w, 2), round(cen, 2), round(depth, 2)


def find_slot(pts, yaw_deg):
    """全周找最宽槽：返回 (世界方位, worst_w, center)。"""
    best = None
    for body_b in range(0, 360, 5):
        w, cen, dep = slot_profile(pts, body_b)
        if w >= NEED_SLOT and (best is None or dep > best[3]):
            best = (body_b, w, cen, dep)
    if best is None:
        return None
    body_b, w, cen, dep = best
    return round(wrap180(yaw_deg + body_b), 1), w, cen, dep


def front_clear(pts, half_deg=15):
    """行走态前向净空：只看 0.50 之外的点。"""
    m = 9.9
    for p in walk_masked(pts):
        a = math.degrees(math.atan2(p[1], p[0]))
        if abs(a) <= half_deg:
            r = math.hypot(p[0], p[1])
            if r < m:
                m = r
    return round(m, 2)


def main():
    log("=== exit_slot v2 start ===")
    pts, pose = snap()
    yaw = math.degrees(pose.get("yaw", 0))
    found = find_slot(pts, yaw)
    if not found:
        print("NO SLOT >= %.2f anywhere" % NEED_SLOT)
        log("no slot")
        return 3
    tgt_world, w, cen, dep = found
    print("slot: world=%+.1f w=%.2f center=%+.2f depth=%.2f (yaw=%+.0f)" % (tgt_world, w, cen, dep, yaw))
    log("slot world=%s w=%s cen=%s dep=%s yaw=%s" % (tgt_world, w, cen, dep, yaw))

    # ---- Phase A: 对准 ----
    t_end = time.time() + 50
    last_yaw, moved, stall = yaw, 0.0, 0
    while time.time() < t_end:
        pts, pose = snap()
        yaw = math.degrees(pose.get("yaw", 0))
        moved += abs(wrap180(yaw - last_yaw))
        last_yaw = yaw
        err = wrap180(tgt_world - yaw)
        log("align yaw=%.1f err=%.1f" % (yaw, err))
        if abs(err) <= 8.0:
            post("/api/vel", {"vx": 0.0, "wz": 0.0, "override_charge": True, "raw": True})
            print("aligned err=%.1f (rotated %.0f)" % (err, moved))
            log("aligned err=%.1f moved=%.1f" % (err, moved))
            break
        wz = max(-0.42, min(0.42, err * 0.025))
        post("/api/vel", {"vx": 0.0, "wz": round(wz, 3), "override_charge": True, "raw": True})
        if moved < 3.0:
            stall += 1
            if stall >= 30:
                post("/api/vel/stop", {})
                print("ABORT rotation stalled")
                log("rot stall")
                return 8
        else:
            stall = 0
        time.sleep(0.3)
    else:
        post("/api/vel/stop", {})
        print("TIMEOUT align")
        log("align timeout")
        return 4

    # ---- Phase B: 直穿 ----
    t_end = time.time() + 60
    start = (pose.get("x", 0), pose.get("y", 0))
    last_pos, stuck, open_run = start, 0, 0
    while time.time() < t_end:
        pts, pose = snap()
        x, y = pose.get("x", 0), pose.get("y", 0)
        yaw = math.degrees(pose.get("yaw", 0))
        trav = math.hypot(x - start[0], y - start[1])
        fm = front_clear(pts)
        w, cen, dep = slot_profile(walk_masked(pts), 0.0)
        log("trav=%.2f fm=%.2f slot=%.2f center=%+.2f dep=%.2f yaw=%.1f" % (trav, fm, w, cen, dep, yaw))
        if fm < FRONT_STOP:
            post("/api/vel/stop", {})
            print("STOP front=%.2f trav=%.2f slot=%.2f" % (fm, trav, w))
            log("front stop fm=%.2f trav=%.2f" % (fm, trav))
            return 5
        open_run = open_run + 1 if fm > 1.5 else 0
        if trav >= 1.2 or open_run >= 3:
            post("/api/vel/stop", {})
            print("ESCAPED trav=%.2f fm=%.2f" % (trav, fm))
            log("escaped trav=%.2f fm=%.2f" % (trav, fm))
            return 0
        if math.hypot(x - last_pos[0], y - last_pos[1]) < 0.012:
            stuck += 1
        else:
            stuck = 0
        last_pos = (x, y)
        if stuck >= 14:
            post("/api/vel/stop", {})
            print("STOP no-progress trav=%.2f fm=%.2f slot=%.2f" % (trav, fm, w))
            log("stuck trav=%.2f" % trav)
            return 6
        # 微调：槽心偏离 >6cm 才动；yaw 项只在大偏差时轻拉
        err = wrap180(tgt_world - yaw)
        wz = 0.0
        if abs(err) > 20.0:
            wz = max(-0.08, min(0.08, err * 0.004))
        if abs(cen) > 0.06 and w < 0.55:
            wz += max(-0.12, min(0.12, -cen * 0.08))
        wz = max(-0.2, min(0.2, wz))
        post("/api/vel", {"vx": 0.10, "wz": round(wz, 3), "override_charge": True, "raw": True})
        time.sleep(0.3)
    post("/api/vel/stop", {})
    print("TIMEOUT walk")
    log("walk timeout")
    return 7


if __name__ == "__main__":
    rc = main()
    print("exit rc=%d" % rc)
    sys.exit(rc)
