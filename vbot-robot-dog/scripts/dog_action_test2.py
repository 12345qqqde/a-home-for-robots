#!/usr/bin/env python3
"""鍗曞姩浣滄祴璇曪細鍚戠嫍涓嬪彂涓€涓畼鏂?atom 棰勮鍔ㄤ綔锛屽苟鎶ュ憡鎵ц鍓嶅悗浣嶅Э銆?""
import json
import sys
import time
import urllib.request

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
DOG = "http://127.0.0.1:8766"

action = sys.argv[1] if len(sys.argv) > 1 else "back"
dist = float(sys.argv[2]) if len(sys.argv) > 2 else 0.25


def state():
    return json.loads(op.open(DOG + "/api/state", timeout=10).read())


def post(path, body, timeout=70):
    r = urllib.request.Request(DOG + path, data=json.dumps(body).encode(),
                               method="POST", headers={"Content-Type": "application/json"})
    return json.loads(op.open(r, timeout=timeout).read())


p0 = state()["pose"]
print("before:", p0)
tid = f"test_{int(time.time()*1000)}"
goal = {"source": "robot_dog", "input_type": "DagPresetRef",
        "input": {"relative_path": "atom/move_param.json",
                  "template_args": [
                      {"name": "task_id", "value_json": json.dumps(tid)},
                      {"name": "base_action_task",
                       "value_json": json.dumps(f"base_action.MOVE_BACKWARD")},
                      {"name": "distance_m", "value_json": json.dumps(dist)},
                      {"name": "tts", "value_json": json.dumps("confirm")},
                  ]}}
t0 = time.time()
res = post("/api/action", {"goal": goal})
print(f"elapsed {time.time()-t0:.1f}s")
print("ok =", res.get("ok"), "status =", res.get("status"), "message =", res.get("message"))
print("send:", (res.get("send") or "")[:300])
print("wait:", (res.get("wait") or "")[:600])
time.sleep(0.5)
p1 = state()["pose"]
print("after:", p1)
print("delta: dx=%.3f dy=%.3f dyaw=%.3f" % (p1["x"]-p0["x"], p1["y"]-p0["y"], p1["yaw"]-p0["yaw"]))

