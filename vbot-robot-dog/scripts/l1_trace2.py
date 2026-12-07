# -*- coding: utf-8 -*-
"""不改源码，用 sys.settrace 抓 loop_l1 抛异常时的精确位置和局部变量。"""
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

TARGET = os.path.abspath(AC.__file__)
BASE = os.path.basename(TARGET)
caught = {}
last_line = {"n": 0}


def _in_target(frame):
    return (os.path.basename(frame.f_code.co_filename) == BASE
            and frame.f_code.co_name == "loop_l1")


def tracer(frame, event, arg):
    if event == "line" and _in_target(frame):
        last_line["n"] = frame.f_lineno
    if event == "exception" and _in_target(frame):
        caught["exc"] = arg
        caught["lineno"] = frame.f_lineno
        caught["frame"] = frame
        caught["locals"] = {k: v for k, v in frame.f_locals.items()
                            if k not in ("a", "SH", "self")}
        caught["self"] = frame.f_locals.get("self")
        return tracer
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
t.join(6)

print("线程结束原因: %s" % (box.get("err") or "6s 超时（仍在循环）"))
print("a.err   = %r" % (a.err,))
print("a.want  = %r" % (a.want,))
print("a.last_pick = %r" % (a.last_pick,))
print("a.ticks_l1 = %d" % a.ticks_l1)
if caught:
    print("\n=== 捕获异常 ===")
    print("异常类型: %s" % (caught["exc"][0].__name__,))
    print("异常消息: %s" % (caught["exc"][1],))
    print("loop_l1 行号: %d" % caught["lineno"])
    print("\n--- 该行源码 ---")
    src = open(TARGET, encoding="utf-8").read().split("\n")
    for i in range(max(0, caught["lineno"] - 4), min(len(src), caught["lineno"] + 2)):
        mark = "  <<< 抛异常处" if i + 1 == caught["lineno"] else ""
        print("  %4d| %s%s" % (i + 1, src[i], mark))
    print("\n--- 局部变量 ---")
    for k, v in caught["locals"].items():
        print("  %-14s %-10s %s" % (k, type(v).__name__, repr(v)[:200]))

    print("\n--- 逐个子表达式求值（找真凶）---")
    fr = caught["frame"]
    sl = fr.f_locals
    self_obj = caught["self"]
    probes = [
        ("self.goal", lambda: self_obj.goal),
        ("self.goal[0]", lambda: self_obj.goal[0]),
        ("self.goal[1]", lambda: self_obj.goal[1]),
        ("pose['x']", lambda: sl["pose"]["x"]),
        ("pose['y']", lambda: sl["pose"]["y"]),
        ("pose['yaw']", lambda: sl["pose"]["yaw"]),
        ("pose.get('yaw')", lambda: sl["pose"].get("yaw")),
        ("math.atan2", lambda: math.atan2),
        ("self.goal[1]-pose['y']", lambda: self_obj.goal[1] - sl["pose"]["y"]),
        ("self.goal[0]-pose['x']", lambda: self_obj.goal[0] - sl["pose"]["x"]),
        ("整行", lambda: math.atan2(self_obj.goal[1] - sl["pose"]["y"],
                                   self_obj.goal[0] - sl["pose"]["x"])
         - sl["pose"]["yaw"]),
    ]
    for name, fn in probes:
        try:
            v = fn()
            print("  OK   %-26s %-10s %s" % (name, type(v).__name__, repr(v)[:80]))
        except Exception as e:
            print("  FAIL %-26s %s: %s" % (name, type(e).__name__, e))
    print("\nself.goal 实际值: %r  type=%s  len=%s"
          % (self_obj.goal, type(self_obj.goal).__name__,
             len(self_obj.goal) if hasattr(self_obj.goal, "__len__") else "n/a"))
    if isinstance(self_obj.goal, list):
        print("  元素类型: %s" % [type(x).__name__ for x in self_obj.goal])
        print("  goal[0]=%r goal[1]=%r" % (self_obj.goal[0], self_obj.goal[1]))
    # 源码里 self.goal 有没有别处被赋成 dict / 字符串下标
    print("\n--- 源码中 self.goal 的所有出现 ---")
    src_all = open(TARGET, encoding="utf-8").read().split("\n")
    for i, l in enumerate(src_all, start=1):
        if "self.goal" in l or "goal =" in l:
            print("  %4d| %s" % (i, l.rstrip()))
else:
    print("\n没抓到异常 —— L1 这次没崩")
