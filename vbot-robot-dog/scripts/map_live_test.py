# -*- coding: utf-8 -*-
"""验证"屏幕上的障碍会自己消失"——直接数渲染出来的像素，不看内部数值。

只看"人站过的那块地方"（正前方 ±15°、半径 1.6~2.4m），别处的墙本来就该一直在。
两种情形：
  A 人走开，视线通畅   → 射线立刻穿过去，当帧就该干净
  B 人走开但被新箱子挡住 → 射线到不了，只能靠时间淡出（这才是原来永久留存的病根）
"""
import os
import sys
import math
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import dog_map as DM


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t


def region_mask(m):
    """人站过的那块地方对应的栅格下标"""
    yy, xx = np.mgrid[0:m.n, 0:m.n]
    wx = (xx - m.n / 2.0) * m.res
    wy = (yy - m.n / 2.0) * m.res
    r = np.hypot(wx, wy)
    ang = np.abs(np.degrees(np.arctan2(wy, wx)))
    return (r >= 1.6) & (r <= 2.4) & (ang <= 15)


def counts(rgb, mask):
    r, g, b = rgb[:, :, 0].astype(int), rgb[:, :, 1].astype(int), rgb[:, :, 2].astype(int)
    live = (r > 240) & (g < 80) & (b < 80)
    orange = (r > 150) & (g > 80) & (g < 200) & (b < 90) & ~live
    return int((live & mask).sum()), int((orange & mask).sum())


def scan(person, box=False):
    """360 束×3 点。正前 ±12°：有人=2m；没人=6m 墙；有箱子=1m 挡住视线。"""
    out = []
    for i in range(360):
        a = math.radians(i)
        front = abs(math.degrees(math.atan2(math.sin(a), math.cos(a)))) < 12
        if front and box:
            d = 1.0
        elif front and person:
            d = 2.0
        else:
            d = 6.0
        for k in (0.9, 1.0, 1.1):
            r = d * k
            out.append([r * math.cos(a), r * math.sin(a), 0.0, r])
    return out


def run(title, box):
    clk = Clock()
    DM.time = clk
    m = DM.OccupancyMap(res=0.05, size_m=16.0)
    mask = region_mask(m)
    pose = {"x": 0.0, "y": 0.0, "yaw": 0.0}
    for _ in range(15):                      # 人站 3 秒
        m.update(pose, scan(True))
        m.decay()
        clk.t += 0.2
    lv0, og0 = counts(m.to_rgb(), mask)
    print(f"=== {title} ===")
    print(f"  站着时：那块地方 亮红 {lv0}  橙色 {og0}")
    rows = []
    for step in range(30):                   # 人走开，再看 6 秒
        m.update(pose, scan(False, box=box))
        m.decay()
        clk.t += 0.2
        if step % 3 == 0:
            lv, og = counts(m.to_rgb(), mask)
            rows.append((round((step + 1) * 0.2, 1), lv, og))
            print(f"  +{(step+1)*0.2:4.1f}s  亮红 {lv:4d}  橙色 {og:4d}")
    ok = True
    if rows[0][1] != 0:
        print("  FAIL 人走开后那块地方还有实时红点")
        ok = False
    if not all(rows[i][2] >= rows[i + 1][2] for i in range(len(rows) - 1)):
        print("  FAIL 橙色没有单调变淡")
        ok = False
    if rows[-1][2] > max(1, og0 * 0.05):
        print(f"  FAIL 6 秒后仍剩 {rows[-1][2]}/{og0}")
        ok = False
    w0 = int(((m.grid > DM.OCC_TH) & m.static).sum())
    for _ in range(100):                     # 20 秒不去看墙
        m.decay()
        clk.t += 0.2
    w1 = int(((m.grid > DM.OCC_TH) & m.static).sum())
    print(f"  墙(静态格) {w0} → {w1}")
    if w0 and w1 < w0 * 0.8:
        print("  FAIL 墙被误擦了")
        ok = False
    print("  ", "PASS" if ok else "FAIL")
    return ok


a = run("A 人走开，视线通畅", box=False)
b = run("B 人走开但被新箱子挡住（射线到不了）", box=True)
print("RESULT", "PASS" if (a and b) else "FAIL")