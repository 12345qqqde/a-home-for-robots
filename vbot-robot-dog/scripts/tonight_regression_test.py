"""今晚两个真 bug 的回归测试（离线，不需要狗）。

bug1: VelocityDriver.update() 只改速度元组、不起发布线程
      → 自主环走 _ensure_vel()+update()，/vel_cmd 一个字节都没发，狗一步不走。
bug2: 标定防撞拿「全局第3小距离」算 TTC，那个点是狗自己的腿，
      腿一摆算出 0.163m/s 假接近率 → 1.07s 判撞 → 标定自杀，机身永远量不出。
      改用站立时实测的安全地板 safe_floor。
"""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "robot_dog", "robot_dog"))

import velocity as V          # noqa: E402
import autonomy_core as AC    # noqa: E402

FAIL = []


def ck(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name.ljust(46), info)
    if not cond:
        FAIL.append(name)


# ---------- bug1：update 必须把发布线程拉起来 ----------
def t_update_autostart():
    d = V.VelocityDriver()
    called = []
    d.start = lambda vx, vy, wz: called.append((vx, vy, wz)) or True
    d._thread = None
    d.update(0.12, 0.0, 0.0)
    ck("update(非零) 必须自动 start 发布线程", called == [(0.12, 0.0, 0.0)],
       str(called))

    called.clear()
    d._thread = None
    d.update(0.0, 0.0, 0.0)
    ck("update(全零) 不该起线程", called == [], str(called))

    class Alive:
        def is_alive(self):
            return True
    d._thread = Alive()
    called.clear()
    d.update(0.2, 0.0, 0.1)
    ck("线程已在跑时 update 不重复 start", called == [], str(called))


# ---------- bug2：安全地板来自实测，且不被自己的腿触发 ----------
def t_safe_floor():
    sm = AC.SelfModel()
    # 造一帧：远处墙 2.0m，自己的腿在 0.17~0.19m 摆动
    def frame(leg):
        pts = []
        for i in range(40):
            a = -math.pi + i * (2 * math.pi / 40)
            pts.append((2.0 * math.cos(a), 2.0 * math.sin(a), 0.0, 2.0))
        for a in (1.2, -1.2, 2.4, -2.4):
            pts.append((leg * math.cos(a), leg * math.sin(a), 0.0, leg))
        return pts

    legs = [0.170, 0.185, 0.175, 0.190, 0.172, 0.188, 0.178, 0.183,
            0.171, 0.186, 0.176, 0.189, 0.173, 0.187, 0.179, 0.184,
            0.174, 0.188, 0.177, 0.182, 0.175, 0.186]
    for lg in legs:
        sm.feed(frame(lg), (0.0, 0.0), moving=False)
    ck("站立基线应采满并 ready", sm.base_ready, "base_n=%d" % len(sm.base))
    ck("静止不该判成移动", sm.moves == 0, "moves=%d" % sm.moves)
    ck("安全地板已量出", sm.safe_floor is not None,
       "floor=%s rest=%s" % (sm.safe_floor, sm.rest_floor))
    if sm.safe_floor is None:
        return
    # 腿摆到基线范围内的任何位置，都不该低于地板
    worst = min(legs)
    ck("自己的腿摆动不该跌破地板", worst >= sm.safe_floor,
       "leg_min=%.3f floor=%.3f" % (worst, sm.safe_floor))
    # 真有东西逼近到 0.10m → 必须低于地板
    ck("真障碍逼近 0.10m 应跌破地板", 0.10 < sm.safe_floor,
       "floor=%.3f" % sm.safe_floor)


if __name__ == "__main__":
    t_update_autostart()
    t_safe_floor()
    print()
    print("%d FAIL" % len(FAIL), FAIL if FAIL else "")
    sys.exit(1 if FAIL else 0)
