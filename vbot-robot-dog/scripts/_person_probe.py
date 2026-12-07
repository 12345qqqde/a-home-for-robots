#!/usr/bin/env python3
"""用狗自带的感知（yolo pose / detections2d）看人，比笔记本 mediapipe 靠谱。"""
import json
import re
import subprocess
import time
import urllib.request

AORTA = "/opt/vita/aorta/bin/aorta"


def run(cmd, t):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=t)
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return "ERR %s" % type(e).__name__


def head(pitch):
    pay = {"target_state": 1, "mode": 0, "req_id": "pp%d" % int(time.time() * 1000),
           "pre_check": False, "action_path": "", "duration_ms": 2500,
           "loop_enabled": False, "playback_rate": 1.0, "target_angles": [float(pitch), 0.0]}
    out = run([AORTA, "service", "call", "/locomotion/head_action", json.dumps(pay)], 25)
    m = re.search(r"status:\s*\"?([A-Z_]+)", out)
    return m.group(1) if m else out[:60]


print("HEAD_UP", head(0.55), flush=True)
time.sleep(2.5)
for topic in ("/perception/detections2d", "/perception/poses"):
    out = run([AORTA, "topic", "echo", topic], 9)
    print("=== %s (%d chars) ===" % (topic, len(out)), flush=True)
    print(out[:1500].replace("\n", " "), flush=True)
try:
    b = urllib.request.urlopen("http://127.0.0.1:8766/api/left.jpg", timeout=15).read()
    open("/tmp/h_now.jpg", "wb").write(b)
    print("FRAME", len(b), flush=True)
except Exception as e:
    print("FRAME ERR", e, flush=True)
print("DONE", flush=True)
