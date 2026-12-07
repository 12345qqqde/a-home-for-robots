# -*- coding: utf-8 -*-
"""sim_test.py —— 驱动模拟狗 + 巡逻大脑，跑一次 GPT 决策闭环并打印结果。"""
import json
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8771"
MODE = sys.argv[2] if len(sys.argv) > 2 else "door"
STEPS = int(sys.argv[3]) if len(sys.argv) > 3 else 6
WAIT = float(sys.argv[4]) if len(sys.argv) > 4 else 70
VISION = (sys.argv[5] if len(sys.argv) > 5 else "0") == "1"


def req(path, body=None, timeout=20):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.loads(f.read().decode() or "{}")


print("start:", req("/api/patrol/start", {"mode": MODE, "max_steps": STEPS,
                                          "vision": VISION}, 15))
t0 = time.time()
last = None
while time.time() - t0 < WAIT:
    time.sleep(5)
    try:
        j = req("/api/patrol", timeout=20)
    except Exception as e:
        print("poll err", e)
        continue
    if last != j.get("step"):
        last = j.get("step")
        print(f"  t={time.time()-t0:.0f}s step={j.get('step')} disp={j.get('displacement')}")
    if not j.get("running"):
        break

j = req("/api/patrol", timeout=20)
print("== state=%s step=%s running=%s disp=%s door_seen=%s" % (
    j.get("state"), j.get("step"), j.get("running"), j.get("displacement"),
    (j.get("door") or {}).get("seen")))
m = j.get("map") or {}
print("== map known=%s occ=%s free=%s frontiers=%s" % (
    m.get("known_cells"), m.get("occ_cells"), m.get("free_cells"),
    len(m.get("explore_frontiers") or [])))
print("== plan len=%s target=%s" % (len(j.get("plan_path") or []), j.get("plan_target")))
print("== log tail:")
for e in (j.get("log") or [])[-14:]:
    print("   [%s] %s" % (e.get("role"), str(e.get("content"))[:300]))
