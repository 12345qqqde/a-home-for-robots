# -*- coding: utf-8 -*-
"""拿到 L1 崩溃的真实 traceback（把 loop_l1 的 except 改成 re-raise）。"""
import inspect
import json
import math
import os
import sys
import threading
import time
import traceback
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
s = json.loads(op.open("http://127.0.0.1:8766/api/state", timeout=12).read())
pts = s.get("lidar") or []
pose = s.get("pose") or {}
SH = {"lock": threading.Lock(), "lidar": pts,
      "ts": {"lidar": time.time(), "odom": time.time()},
      "pose": dict(pose), "locomotion": dict(s.get("locomotion") or {}),
      "bms": dict(s.get("bms") or {}), "imu": {}, "imu_hist": []}


class FV:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)


a = AC.Autonomy(SH, lambda: FV(), log=lambda m: None)
a.auto = True
w = pose.get("yaw", 0) + math.radians(-120)
a.goal = [pose.get("x", 0) + 2.5 * math.cos(w), pose.get("y", 0) + 2.5 * math.sin(w)]

import textwrap
src = textwrap.dedent(inspect.getsource(AC.Autonomy.loop_l1))
# 去掉 except 里的吞异常，换成 re-raise
lines = src.split("\n")
out = []
skip = False
for ln in lines:
    if "except Exception as e:" in ln:
        out.append(ln)
        out.append(" " * (len(ln) - len(ln.lstrip()) + 4) + "raise")
        skip = True
        continue
    if skip:
        ind = len(ln) - len(ln.lstrip())
        if ln.strip() and ind <= 12:
            skip = False
        else:
            continue
    out.append(ln)
src = "\n".join(out)

ns = {}
exec(compile(src, "<l1_reraise>", "exec"), AC.__dict__, ns)
box = {}


def run():
    try:
        ns["loop_l1"](a)
    except BaseException as e:
        box["tb"] = traceback.format_exc()
        tb = sys.exc_info()[2]
        while tb.tb_next:
            tb = tb.tb_next
        box["frame"] = tb.tb_frame


t = threading.Thread(target=run, daemon=True)
t.start()
t.join(8)
if "tb" in box:
    print(box["tb"])
    fr = box["frame"]
    ln = fr.f_lineno
    print("崩溃行号 %d" % ln)
    print("--- 改写后源码 28-46 行 ---")
    for i, l in enumerate(src.split("\n")[27:46], start=28):
        mark = " <<<" if i == ln else ""
        print("  %3d| %s%s" % (i, l, mark))
    print("self.goal = %r (type %s)" % (getattr(a, "goal", "<none>"),
                                        type(getattr(a, "goal", None)).__name__))
    print("--- 崩溃帧局部变量 ---")
    for k, val in fr.f_locals.items():
        if k in ("a", "SH", "self"):
            continue
        print("  %-12s %-10s %s" % (k, type(val).__name__, repr(val)[:180]))
else:
    print("8s 内没崩；want=%s last_pick=%s err=%s" % (a.want, a.last_pick, a.err))
