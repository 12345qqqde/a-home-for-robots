"""官方规格回退 + 外部模式不复利的离线验证（不动狗、不耗电）。

背景（2026-12-06 审计 + 用户 m05739「为什么不直接找官方的信息」）：
  机身尺寸此前只有「在线量」一条路，量不出来 = unlearned 闸把狗锁死。
  现在量不到时回退厂家官方规格（vbot.cn 站立 613×339×569mm，见
  official_spec.py），狗至少能走；量出来后仍以实测为准。

验证四件事：
  1. geom() 官方回退的值与来源标记正确（0.1695 / 0.3065 / 对角 0.350）；
  2. 官方回退下 unlearned 闸解除：真实腿分布（±60~120°，|y| 0.23~0.35，
     实测来自 12×30° 扇区扫描）不再被 panic 锁死 —— 能前进；
     （旋转闸仍保守：腿在扫掠半径内 → 未学习时不开转，这是有意的。）
  3. panic 判据换「物理半宽」不等于放宽安全：走廊足迹内的真障碍
     （|y| < 0.1695 且 d < PANIC_D）依然硬停。
  4. 外部模式读 ext_cmd 不读 self.out（审计#4）：斥力输出不再回喂，
     恒定指令 30 拍输出恒定、ext_cmd 不被改写 —— 复利转圈不复现。
"""
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC
import official_spec

ok, bad = [], []


def check(name, cond, detail=""):
    (ok if cond else bad).append(name)
    print("%s %-46s %s" % ("PASS" if cond else "FAIL", name, detail))


class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)
        self.n = 0

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)
        self.n += 1

    def halt(self, settle=0.0):
        self.last = (0.0, 0.0, 0.0)


class Harness:
    def __init__(self):
        self.SH = {"lock": threading.Lock(), "lidar": [], "ts": {},
                   "pose": {"x": 0.0, "y": 0.0, "yaw": 0.0},
                   "locomotion": {"motion": "IDLE"},
                   "bms": {"charging": False}}
        self.vel = FakeVel()
        self.a = AC.Autonomy(self.SH, lambda: self.vel, lambda *x: None)
        self.a.auto = True
        self.a.external = False

    def feed_pts(self, pts, age=0.05):
        now = time.time()
        self.SH["lidar"] = [[x, y, z, math.hypot(x, y)] for x, y, z in pts]
        self.SH["ts"]["lidar"] = now - age
        self.a._near_seen = 0.0
        for k in list(self.a.block):
            self.a.block[k] = 0
        self.a._tick_l0(now)
        return self.vel.last, dict(self.a.block)


def wall(dist, half=1.2, n=60, z=0.2):
    return [(dist, -half + 2 * half * i / (n - 1), z) for i in range(n)]


def pole(dist, ang, z=0.25):
    return [(dist * math.cos(ang), dist * math.sin(ang), z)]


def main():
    # ---- 1. geom() 官方回退 ----
    h = Harness()
    g = h.a.geom()
    check("geom() 回退 src=official",
          bool(g) and g.get("src") == "official", "g=%s" % (g,))
    check("half_w == 官方 0.339/2",
          abs(g["half_w"] - official_spec.HALF_W) < 1e-12
          and abs(g["half_w"] - 0.1695) < 1e-12)
    check("nose == 最坏情况 0.613/2",
          abs(g["nose"] - official_spec.NOSE_WORST) < 1e-12
          and abs(g["nose"] - 0.3065) < 1e-12)
    check("corner == 站立包络对角线一半",
          abs(g["corner"] - official_spec.CORNER) < 1e-9
          and abs(g["corner"] - 0.3503) < 0.001)

    # ---- 2. unlearned 闸解除：真实腿分布可前进 ----
    legs = [(0.05, 0.25, 0.10), (-0.05, 0.30, 0.10),
            (0.05, -0.25, 0.10), (-0.05, -0.30, 0.10),
            (0.0, 0.23, 0.10), (0.0, -0.23, 0.10)]
    h.a.want = (0.22, 0.0)
    v, b = h.feed_pts(wall(4.0) + legs)
    check("腿(0.23~0.35,|y|>物理半宽) 不锁前进", v[0] > 0.1,
          "vx=%.3f block=%s" % (v[0], b))
    check("unlearned 计数不再出现", not b.get("unlearned"), "block=%s" % b)

    # ---- 3. 物理半宽不放宽安全：足迹内真障碍仍硬停 ----
    v, b = h.feed_pts(wall(4.0) + legs + pole(0.30, 0.0))
    check("走廊足迹内 0.30m 障碍硬停", v[0] == 0.0, "vx=%.3f" % v[0])
    # 侧向贴身（|y| 0.10 < 物理半宽）也必须停
    v, b = h.feed_pts(wall(4.0) + legs + pole(0.30, math.radians(80)))
    check("侧向 0.30m(|y|=0.295>半宽) 不锁前进", v[0] > 0.1, "vx=%.3f" % v[0])
    # 注意 d 必须取在 0.20 盲区半径之外 —— 更近的点属于既有盲区设计
    # （HARD_D=0.60 在它之前拦），不是 panic 的职责范围。
    v, b = h.feed_pts(wall(4.0) + [(0.19, 0.10, 0.2)])
    check("侧向 0.215m(|y|=0.10<半宽) 硬停", v[0] == 0.0, "vx=%.3f" % v[0])

    # ---- 4. 外部模式不复利（审计#4 复现用例）----
    h2 = Harness()
    h2.a.auto = False
    h2.a.external = True
    h2.a.ext_cmd = (0.22, 0.0)
    # 左前 1.0m 一根杆：不触发任何硬闸（d>PANIC_D，不在运动带），
    # 只产生斥力。旧代码读 self.out 回喂 → 斥力逐拍复利 → 24 拍后
    # vx=0、wz=-0.6 原地转圈。
    world = wall(4.0) + pole(1.0, math.radians(60))
    h2.a.last_cmd = time.time()     # 先喂指令时刻，否则首拍就进 deadman
    v1, _ = h2.feed_pts(world)
    for _ in range(29):
        h2.a.last_cmd = time.time()
        v30, _ = h2.feed_pts(world)
    check("ext_cmd 不被斥力改写", h2.a.ext_cmd == (0.22, 0.0),
          "ext_cmd=%s" % (h2.a.ext_cmd,))
    check("30 拍输出恒定（无复利）",
          abs(v30[0] - v1[0]) < 1e-6 and abs(v30[2] - v1[2]) < 1e-6,
          "t1=(%.3f,%.3f) t30=(%.3f,%.3f)" % (v1[0], v1[2], v30[0], v30[2]))
    check("输出有界（不出现 wz=-0.6 转圈）", abs(v30[2]) < 0.2,
          "wz=%.3f" % v30[2])

    # ---- 5. 标定行程自适应公式（离线代数核对）----
    # move_min=0.0979（实测）→ cal_dist=4×0.0979=0.392m，而不是 0.10
    cal_dist = min(0.50, max(AC.Autonomy.CAL_DIST, (AC.SelfModel.NEED + 1) * 0.0979))
    check("自适应行程 0.392m（覆盖 NEED 次比对）",
          abs(cal_dist - 0.3916) < 1e-6, "cal_dist=%.4f" % cal_dist)
    cal_dist0 = min(0.50, max(AC.Autonomy.CAL_DIST, (AC.SelfModel.NEED + 1) * 0.03))
    check("低噪底仍保底 0.12m", abs(cal_dist0 - 0.12) < 1e-9,
          "cal_dist=%.4f" % cal_dist0)

    print("\n%d PASS / %d FAIL" % (len(ok), len(bad)))
    for n in bad:
        print("FAILED:", n)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
