#!/usr/bin/env python3
"""run_mission.py —— 起任务 + 每 5s 打印进度，同时盯狗侧节点健康（验证不泄漏）。

用法: python scripts/run_mission.py [steps] [vision] [mode] [watch_s]
"""
import json
import sys
import time
import urllib.request

BRAIN = "http://127.0.0.1:8770"
NODE = "http://127.0.0.1:8766"
STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 14
VISION = (sys.argv[2] if len(sys.argv) > 2 else "1") == "1"
MODE = sys.argv[3] if len(sys.argv) > 3 else "door"
WATCH = int(sys.argv[4]) if len(sys.argv) > 4 else 240


def get(u, t=12):
    return json.loads(urllib.request.urlopen(u, timeout=t).read())


def post(u, body, t=25):
    r = urllib.request.Request(u, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


print("wake:", post(NODE + "/api/wake", {}), flush=True)
time.sleep(3)
goal = ("找到这个房间的门/出口。没看见门就朝雷达净空最大的方向探索；"
        "累计原地转过约一圈还没看到门，必须朝净空≥0.5m 且没去过的方向走出去"
        "0.4~0.6m 换一个区域，不要原地打转。")
print("start:", post(BRAIN + "/api/patrol/start",
                     {"goal": goal, "max_steps": STEPS, "vision": VISION,
                      "mode": MODE}), flush=True)

t0 = time.time()
last_step = -1
base_threads = None
while time.time() - t0 < WATCH:
    time.sleep(5)
    try:
        d = get(BRAIN + "/api/patrol")
    except Exception as e:
        print("patrol ERR", type(e).__name__, flush=True)
        continue
    try:
        h = get(NODE + "/api/health", 8)
    except Exception:
        h = {}
    st = h.get("system_threads")
    if base_threads is None and st:
        base_threads = st
    mp = d.get("map") or {}
    print("[%3ds] %-8s step=%-3s disp=%-9s llm=%s known=%s fr=%s | "
          "threads=%s(+%s) children=%s restarts=%s" % (
              int(time.time() - t0), d.get("state"), d.get("step"),
              d.get("displacement"), (d.get("llm_secs") or [])[-2:],
              mp.get("known_cells"), len(mp.get("frontiers") or []),
              st, (st - base_threads) if (st and base_threads) else "?",
              h.get("children"),
              sum(v.get("restarts", 0) for v in (h.get("streams") or {}).values())),
          flush=True)
    if d.get("step") != last_step:
        last_step = d.get("step")
        for e in (d.get("log") or [])[-3:]:
            c = (e.get("content") or "")[:150]
            print("      [%s] %s" % (e.get("role"), c), flush=True)
    if d.get("state") in ("done", "stopped", "error"):
        print("FINAL", d.get("state"), "steps", d.get("step"),
              "disp", d.get("displacement"), flush=True)
        for e in (d.get("log") or [])[-8:]:
            print("  [%s] %s" % (e.get("role"),
                                 (e.get("content") or "")[:200]), flush=True)
        break
