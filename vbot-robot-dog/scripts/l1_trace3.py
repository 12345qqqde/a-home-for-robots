# -*- coding: utf-8 -*-
"""定位 L1 TypeError 的真实位置：记录每次 exception 事件的行号 + f_lasti + 帧内 globals。"""
import dis
import json
import math
import os
import sys
import threading
import time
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

BASE = os.path.basename(os.path.abspath(AC.__file__))
events = []
lines_seen = []


def _in_target(fr):
    return (os.path.basename(fr.f_code.co_filename) == BASE
            and fr.f_code.co_name == "loop_l1")


def tracer(fr, event, arg):
    if _in_target(fr):
        if event == "line":
            lines_seen.append(fr.f_lineno)
        elif event == "exception":
            events.append({
                "lineno": fr.f_lineno,
                "lasti": fr.f_lasti,
                "exc": "%s: %s" % (arg[0].__name__, arg[1]),
                "frame": fr,
                "self": fr.f_locals.get("self"),
                "locals": {k: v for k, v in fr.f_locals.items()
                           if k not in ("a", "SH", "self")},
            })
    return tracer


box = {}


def run():
    sys.settrace(tracer)
    try:
        AC.Autonomy.loop_l1(a)
    except BaseException as e:
        box["err"] = "%s: %s" % (type(e).__name__, e)
    finally:
        sys.settrace(None)


t = threading.Thread(target=run, daemon=True)
t.start()
t.join(5)

print("线程: %s" % (box.get("err") or "5s 超时"))
print("a.err = %r" % (a.err,))
print("a.ticks_l1 = %d   exception 事件数 = %d" % (a.ticks_l1, len(events)))
print("最近 12 个 line 事件: %s" % lines_seen[-12:])

if not events:
    print("没抓到 exception 事件")
    raise SystemExit(0)

ev = events[0]
print("\n=== 第一个 exception 事件 ===")
print("f_lineno=%d  f_lasti=%d  %s" % (ev["lineno"], ev["lasti"], ev["exc"]))

# 用 dis 找 f_lasti 对应的指令
code = ev["frame"].f_code
print("\n--- f_lasti 附近指令 ---")
ins = list(dis.get_instructions(code))
for i in ins:
    if abs(i.offset - ev["lasti"]) <= 24:
        mark = "  <<< lasti" if i.offset == ev["lasti"] else ""
        ln = getattr(i, "starts_line", None) or getattr(i, "lineno", None)
        print("  off=%-4d line=%-5s %-22s %s%s"
              % (i.offset, ln, i.opname, repr(i.argval)[:60], mark))

# 帧自己的 globals 里，math 是什么
fr = ev["frame"]
print("\n--- 帧 globals 检查 ---")
for nm in ("math", "time", "SAFE_MIN", "CRUISE", "SLOW_D", "MAX_WZ", "NSECT"):
    v = fr.f_globals.get(nm, "<缺失>")
    print("  globals[%-10s] %-28s %s" % (nm, type(v).__name__, repr(v)[:70]))
print("  builtins[math] = %s" % type(fr.f_builtins.get("math")).__name__
      if hasattr(fr, "f_builtins") else "")

print("\n--- 帧内 locals 类型 ---")
for k, v in ev["locals"].items():
    print("  %-12s %-10s %s" % (k, type(v).__name__, repr(v)[:120]))

self_obj = ev["self"]
print("\nself.goal = %r (%s)" % (self_obj.goal, type(self_obj.goal).__name__))
print("self.passages = %r (%s)" % (self_obj.passages, type(self_obj.passages).__name__))
print("self.real_obs = %r (%s)" % (self_obj.real_obs, type(self_obj.real_obs).__name__))
if self_obj.passages:
    print("  passages[0] type = %s" % type(self_obj.passages[0]).__name__)
if self_obj.real_obs:
    print("  real_obs[0] type = %s" % type(self_obj.real_obs[0]).__name__)

print("\n=== 全部 exception 事件行号分布 ===")
from collections import Counter
print(Counter((e["lineno"], e["exc"]) for e in events))
