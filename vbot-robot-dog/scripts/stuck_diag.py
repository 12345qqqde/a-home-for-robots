#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""只读诊断：把狗此刻的真实雷达点喂进本地 L0，看哪道闸把速度清零。

不改任何代码，不部署。只回答三个问题：
  1. 0.20~0.35m 这个区间里有多少点、分布在哪 —— 是不是狗自己的身体
  2. 转向时 sd 带（|uy|>0.5）里最近点是多少 —— turn 闸（corner=0.350）是不是被自己腿挡住
  3. panic 触发点的 d/x/y —— 是不是自己的头/胸
"""
import json
import math
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "robot_dog", "robot_dog"))
import autonomy_core as AC  # noqa: E402

DOG = "http://127.0.0.1:8766"


def get(p):
    for _ in range(6):
        try:
            return json.loads(urllib.request.urlopen(DOG + p, timeout=8).read())
        except Exception:
            time.sleep(1)
    return {}


class V:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)

    def halt(self, settle=0.0):
        self.last = (0.0, 0.0, 0.0)


def main():
    st = get("/api/state")
    au = get("/api/auto")
    pts = st.get("lidar") or []
    pose = st.get("pose") or {}
    print("=== 现场 ===")
    print("pose=(%.3f,%.3f) yaw=%.1f°  lidar_n=%d  raw=%s" % (
        pose.get("x") or 0, pose.get("y") or 0,
        math.degrees(pose.get("yaw") or 0), len(pts),
        (st.get("lidar_meta") or {}).get("raw_points")))
    print("auto=%s out=%s want=%s front=%s front_n=%s corridor=%s" % (
        au.get("auto"), au.get("out"), au.get("want"), au.get("front"),
        au.get("front_n"), au.get("corridor")))
    bl = au.get("block") or {}
    print("block: turn=%s panic=%s front=%s hard=%s brake=%s veto=%s" % (
        bl.get("turn"), bl.get("panic"), bl.get("front"), bl.get("hard"),
        bl.get("brake"), bl.get("veto")))
    print("limits: %s" % json.dumps(au.get("limits"), ensure_ascii=False))
    g = ((au.get("geom") or {}).get("effective")) or {}
    print("geom.effective: %s" % json.dumps(g, ensure_ascii=False))
    print("TOUCH_D=%.4f HARD_D=%.4f FRONT_STOP_D=%.4f PANIC_D=%.4f "
          "SELF_HARD_R=%.3f SELF_R=%.3f" % (
              AC.TOUCH_D, AC.HARD_D, AC.FRONT_STOP_D, AC.PANIC_D,
              AC.SELF_HARD_R, AC.SELF_R))

    if not pts:
        print("!! 没有雷达点，无法诊断")
        return

    # ---- 1. 近场分区统计（不经过任何掩码，看原始点）----
    half_w_phys = g.get("half_w", AC.official_spec.HALF_W)
    bands = [(0.0, 0.20, "d<0.20 被 SELF_HARD_R 跳过"),
             (0.20, AC.PANIC_D, "0.20~PANIC_D  panic 判据区"),
             (AC.PANIC_D, AC.TOUCH_D + AC.TOUCH_MARGIN, "PANIC_D~0.35  front/hard 判据区"),
             (0.35, 0.52, "0.35~0.52  turn 闸 corner 之外但仍在自身区"),
             (0.52, 1.20, "0.52~1.20  斥力区/环境")]
    print("\n=== 原始点按距离分区（共 %d 点）===" % len(pts))
    for lo, hi, note in bands:
        sel = []
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if lo <= d < hi:
                sel.append((d, x, y, math.degrees(math.atan2(y, x))))
        if not sel:
            print("  [%.2f,%.2f) 0 点   %s" % (lo, hi, note))
            continue
        angs = sorted(a for _, _, _, a in sel)
        # 角度覆盖：按 30° 分桶
        buckets = {}
        for a in angs:
            buckets[int((a + 180) // 30)] = buckets.get(int((a + 180) // 30), 0) + 1
        cov = " ".join("%d°:%d" % (k * 30 - 180 + 15, v)
                       for k, v in sorted(buckets.items()))
        print("  [%.2f,%.2f) %3d 点  %s" % (lo, hi, len(sel), note))
        print("      最近 d=%.3f  最远 d=%.3f  角度桶 %s" % (
            min(s[0] for s in sel), max(s[0] for s in sel), cov))

    # ---- 2. panic 判据命中的点（abs(y)<半宽 且 x>-0.05 且 d<PANIC_D 且 d>=SELF_HARD_R）----
    hit = []
    for p in pts:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = float(p[0]), float(p[1])
        d = math.hypot(x, y)
        if d < AC.SELF_HARD_R or d >= AC.PANIC_D:
            continue
        if abs(y) < half_w_phys and x > -0.05:
            hit.append((d, x, y, math.degrees(math.atan2(y, x))))
    hit.sort()
    print("\n=== panic 判据命中 %d 点（半宽=%.4f）===" % (len(hit), half_w_phys))
    for d, x, y, a in hit[:12]:
        print("  d=%.3f x=%+.3f y=%+.3f 方位=%+6.1f°" % (d, x, y, a))

    # ---- 3. 转向时 sd 带（|uy|>0.5）两侧最近点 vs corner ----
    corner = g.get("corner", AC.official_spec.CORNER)
    print("\n=== 侧向 sd 带（|uy|>0.5）最近点 vs turn_lim=corner=%.4f ===" % corner)
    for side, sgn in (("左(+y)", 1), ("右(-y)", -1)):
        cand = []
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if d < 1e-6 or d >= AC.SELF_HARD_R:
                continue
            if abs(y / d) > 0.5 and (1 if y > 0 else -1) == sgn:
                cand.append((d, x, y, math.degrees(math.atan2(y, x))))
        cand.sort()
        if not cand:
            print("  %s: 无点" % side)
            continue
        blocked = [c for c in cand if c[0] < corner]
        print("  %s: %d 点，最近 d=%.3f 方位=%+.1f°  <corner 的 %d 点 → %s" % (
            side, len(cand), cand[0][0], cand[0][3], len(blocked),
            "转向被拦" if blocked else "转向放行"))
        for d, x, y, a in cand[:6]:
            print("      d=%.3f x=%+.3f y=%+.3f 方位=%+6.1f°  %s" % (
                d, x, y, a, "<-- 拦转向" if d < corner else ""))

    # ---- 4. 本地回放：真实点喂 _tick_l0，看哪些闸动作 ----
    print("\n=== 本地回放真实点（未学出掩码，is_self 全 False）===")
    for want in ((0.22, 0.0), (0.22, 0.6), (0.22, -0.6), (0.0, 0.6)):
        SH = {"lock": threading.Lock(), "lidar": pts,
              "ts": {"lidar": time.time() - 0.05},
              "pose": {"x": pose.get("x") or 0.0, "y": pose.get("y") or 0.0,
                       "yaw": pose.get("yaw") or 0.0},
              "locomotion": {"motion": "IDLE"}, "bms": {"charging": False}}
        v = V()
        a = AC.Autonomy(SH, lambda: v, lambda *x: None)
        a.auto = True
        a.external = False
        a.want = want
        a.last_cmd = time.time()
        a._near_seen = 0.0
        for k in list(a.block):
            a.block[k] = 0
        a._tick_l0(time.time())
        b = {k: n for k, n in a.block.items() if n}
        print("  want=%-14s → out=(%.3f, %.3f)  front=%.3f corr=%.3f  闸=%s" % (
            str(want), v.last[0], v.last[2], a.front_raw, a.corridor,
            json.dumps(b, ensure_ascii=False)))


if __name__ == "__main__":
    main()
