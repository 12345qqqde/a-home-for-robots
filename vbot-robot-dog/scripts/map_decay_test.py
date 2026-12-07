#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证「按时间做避障」：人走开后，他站过的格子必须自己消失。

三种情形：
  A 人站在正前 2m，3 秒后走开，射线能穿过原位置 → 应被空闲证据擦掉
  B 人走开，但前面多了个箱子挡住视线，射线再也到不了原位置
    → 只能靠时间衰减擦掉（这是用户说的"点一直存在"的真凶）
  C 墙一直在 → 升级为静态，20 秒后仍然是障碍，不能被误擦
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "robot_dog", "robot_dog"))
import dog_map as DM


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t


CLK = Clock()
DM.time = CLK          # 让 update()/decay() 用可控时间


def scan(person=None, box=None, wall=8.0, n=360):
    """机器人在原点朝 +x；person/box = (距离, 半宽角rad)。"""
    pts = []
    for i in range(n):
        a = -math.pi + 2 * math.pi * i / n
        d = wall
        for obj in (person, box):
            if obj and abs(a - obj[0]) <= obj[1]:
                d = min(d, obj[2])
        pts.append([round(d * math.cos(a), 3), round(d * math.sin(a), 3),
                    0.0, round(d, 3)])
    return pts


def cell(m, x, y):
    gx, gy = m.w2g(x, y)
    return float(m.grid[gy, gx]), bool(m.static[gy, gx])


def run(m, sc, seconds, hz=5.0):
    n = int(seconds * hz)
    for _ in range(n):
        CLK.t += 1.0 / hz
        m.update({"x": 0, "y": 0, "yaw": 0}, sc)
        m.decay(CLK.t)


def main():
    ok = True
    # ---------- A：人走开，视线通畅 ----------
    m = DM.OccupancyMap(res=0.05, size_m=24.0)
    run(m, scan(person=(0.0, 0.10, 2.0)), 3.0)
    v0, s0 = cell(m, 2.0, 0.0)
    run(m, scan(), 3.0)
    v1, s1 = cell(m, 2.0, 0.0)
    a_ok = v0 > DM.OCC_TH and v1 < DM.OCC_TH
    ok &= a_ok
    print(f"A 视线通畅：站人时 {v0:+.2f} → 走开3s后 {v1:+.2f}  "
          f"{'PASS' if a_ok else 'FAIL'}")

    # ---------- B：人走开，但被新箱子挡住（射线到不了） ----------
    m = DM.OccupancyMap(res=0.05, size_m=24.0)
    run(m, scan(person=(0.0, 0.10, 2.0)), 3.0)
    v0, _ = cell(m, 2.0, 0.0)
    blocked = scan(box=(0.0, 0.14, 1.0))
    for secs in (2, 5, 10, 20):
        run(m, blocked, secs - (0 if secs == 2 else {5: 2, 10: 5, 20: 10}[secs]))
        v, st = cell(m, 2.0, 0.0)
        print(f"B 被遮挡：走开后 {secs:2d}s → {v:+.2f} "
              f"{'障碍' if v > DM.OCC_TH else '已消失'}")
    vB, _ = cell(m, 2.0, 0.0)
    b_ok = v0 > DM.OCC_TH and vB < DM.OCC_TH
    ok &= b_ok
    print(f"B 结论：{'PASS 幽灵障碍自己淡掉了' if b_ok else 'FAIL 点还在'}")

    # ---------- C：墙必须留住 ----------
    m = DM.OccupancyMap(res=0.05, size_m=24.0)
    run(m, scan(), 12.0)
    w0, ws = cell(m, 8.0, 0.0)
    # 之后 20 秒都看不到那面墙（被近处箱子全挡）
    near = scan(box=(0.0, math.pi, 1.0))
    run(m, near, 20.0)
    w1, ws1 = cell(m, 8.0, 0.0)
    c_ok = ws and w1 > DM.OCC_TH
    ok &= c_ok
    print(f"C 静态墙：{w0:+.2f}(static={ws}) → 遮挡20s后 {w1:+.2f}"
          f"(static={ws1})  {'PASS 墙留住了' if c_ok else 'FAIL 墙被误擦'}")

    st = m.stats()
    print("stats:", st)
    print("ALL", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())