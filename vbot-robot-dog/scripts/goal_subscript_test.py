# -*- coding: utf-8 -*-
"""验证 984 行修复：goal 是元组，L1 给目标加分时必须用整数下标。

回归三层：
  1. 源码层：磁盘文件里 goal 的下标全是整数（防笔误再犯）
  2. 字节码层：运行时 loop_l1 里 goal 的两个下标常量是整数，不是 'x'
  3. 行为层：真线程跑 loop_l1，给了 goal 之后不再抛 TypeError 且能算出 want

L1 逻辑只在 loop_l1 的 while 循环里（没有 _tick_l1），所以行为层必须起线程。
Autonomy.__init__(self, sh, vel_get, log=print) —— 只要三个参数。
"""
import dis
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

fails = []


def check(name, cond, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + name + (("  | " + extra) if extra else ""))
    if not cond:
        fails.append(name)


print("=== 1. 源码层：goal 下标必须是整数 ===")
raw = open(os.path.abspath(AC.__file__), "rb").read()
n_x = raw.count(b'goal["x"]') + raw.count(b"goal['x']")
check("goal[\"x\"] / goal['x'] 不存在", n_x == 0, "出现 %d 次" % n_x)
check("goal[0] 存在（x 分量）", raw.count(b"goal[0]") >= 1,
      "出现 %d 次" % raw.count(b"goal[0]"))
check("goal[1] 存在（y 分量）", raw.count(b"goal[1]") >= 1,
      "出现 %d 次" % raw.count(b"goal[1]"))
lines = raw.decode("utf-8").split("\n")
# 不硬编码行号（加注释会挪行）：按内容找 ga = math.atan2(...) 那一行
ga_lines = [(i + 1, ln) for i, ln in enumerate(lines)
            if "ga = math.atan2(" in ln and "self.goal" in ln]
check("恰好一行 ga = math.atan2(self.goal...)", len(ga_lines) == 1,
      "命中 %d 行: %r" % (len(ga_lines), [n for n, _ in ga_lines]))
if ga_lines:
    n, ga = ga_lines[0]
    check("该行用 goal[0] 取 x 且不含 goal[\"x\"]",
          "self.goal[0] - pose" in ga and 'goal["x"]' not in ga,
          "L%d %s" % (n, ga.strip()[:80]))

print("\n=== 2. 字节码层：运行时 loop_l1 的 goal 下标常量 ===")
ins = list(dis.get_instructions(AC.Autonomy.loop_l1.__code__))
subs = []
for k, i in enumerate(ins):
    if i.opname == "LOAD_ATTR" and i.argval == "goal" and k + 2 < len(ins):
        idx = ins[k + 1]
        if ins[k + 2].opname == "BINARY_SUBSCR":
            subs.append((i.offset, idx.opname, idx.argval, ins[k + 2].offset))
print("  goal 的下标指令:")
for off_a, op, val, off_s in subs:
    print("    LOAD_ATTR goal @%-4d -> %-11s %-6r -> BINARY_SUBSCR @%d"
          % (off_a, op, val, off_s))
vals = [v for _, _, v, _ in subs]
check("goal 下标全为整数", len(vals) > 0 and all(isinstance(v, int) for v in vals),
      "实际=%r" % (vals,))
check("goal 下标恰为 {0, 1}", sorted(vals) == [0, 1], "实际=%r" % (vals,))


# ---------------- 行为层夹具 ----------------
class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)

    def halt(self):
        self.last = (0.0, 0.0, 0.0)


def make_sh():
    """L1 需要的 SH 键：lock / lidar / ts.lidar / pose / bms。"""
    pts = []
    for k in range(90):
        t = -math.pi + k * (2 * math.pi / 90)
        pts.append([2.0 * math.cos(t), 2.0 * math.sin(t)])   # r=2.0 一圈，远大于 SELF_R
    return {
        "lock": threading.RLock(),
        "lidar": pts,
        "ts": {"lidar": time.time()},
        "pose": {"x": 0.0, "y": 0.0, "yaw": 0.0},
        "bms": {"charge_state": "IDLE", "current_ma": -2000.0, "charging": False},
    }


def run_l1(goal, ticks=4, timeout=6.0):
    """起真线程跑 loop_l1，等够 ticks 拍后收工，返回 (err, stats)。"""
    a = AC.Autonomy(make_sh(), lambda: FakeVel(), log=lambda *x: None)
    a.goal = goal
    a.goal_src = "test" if goal else ""
    a.auto = True
    th = threading.Thread(target=a.loop_l1, daemon=True)
    th.start()
    t0 = time.time()
    while a.ticks_l1 < ticks and time.time() - t0 < timeout:
        time.sleep(0.05)
    a.auto = False                      # 让循环体不再干活（线程是 daemon，会随进程退出）
    return a.err, a.stats()


print("\n=== 3. 行为层：给 goal 后 L1 不再崩 ===")
err, st = run_l1((0.35, 2.04))
check("ticks_l1 有推进（循环真跑了）", st.get("ticks_l1", 0) >= 2,
      "ticks_l1=%r" % st.get("ticks_l1"))
check("err 为空（无 TypeError）", not err, "err=%r" % err)
check("want 已算出且非零", tuple(st.get("want") or (0, 0)) != (0.0, 0.0),
      "want=%r" % (st.get("want"),))
# stats() 里 last_pick 的键名是 "pick"（autonomy_core.py:1475），不是 "last_pick"
check("pick 非空（stats 键名是 pick）", st.get("pick") is not None,
      "pick=%r" % (st.get("pick"),))
print("  want=%r pick=%r" % (st.get("want"), st.get("pick")))

print("\n=== 4. 回归：不给 goal 时行为不变 ===")
err2, st2 = run_l1(None)
check("err 为空", not err2, "err=%r" % err2)
check("want 非零（无目标也应自己选向）", tuple(st2.get("want") or (0, 0)) != (0.0, 0.0),
      "want=%r" % (st2.get("want"),))

print("\n=== 5. 回归：goal 为空 tuple / 短元组时不抛异常 ===")
for g in ((), (1.0,)):
    e, _ = run_l1(g, ticks=3)
    check("goal=%r 不抛异常" % (g,), not e, "err=%r" % e)

print("\n=== 6. 回归：goal 方向真的影响了打分（不是白改）===")
# 目标在正左方（+y 方向，ga≈+pi/2）应把左侧扇区选出来
err3, st3 = run_l1((0.0, 5.0))
pick = st3.get("pick") or {}
check("err 为空", not err3, "err=%r" % err3)
check("选中扇区偏左（ang>0）", pick.get("ang", 0) > 0, "pick=%r" % (pick,))

print("\n%s" % ("全部通过" if not fails else "失败 %d 项: %s" % (len(fails), fails)))
sys.exit(1 if fails else 0)
