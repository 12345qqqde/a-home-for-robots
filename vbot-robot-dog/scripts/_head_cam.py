#!/usr/bin/env python3
"""抓抬头前/后/低头三张头部相机原图，供像素级对比与给用户看。"""
import json
import re
import subprocess
import time
import urllib.request

AORTA = "/opt/vita/aorta/bin/aorta"


def head(pitch, ms=3000):
    payload = {"target_state": 1, "mode": 0, "req_id": "hc%d" % int(time.time() * 1000),
               "pre_check": False, "action_path": "", "duration_ms": ms,
               "loop_enabled": False, "playback_rate": 1.0,
               "target_angles": [float(pitch), 0.0]}
    p = subprocess.run([AORTA, "service", "call", "/locomotion/head_action",
                        json.dumps(payload, ensure_ascii=False)],
                       capture_output=True, text=True, timeout=25)
    out = (p.stdout or "") + (p.stderr or "")
    m = re.search(r"status:\s*\"?([A-Z_]+)", out)
    return m.group(1) if m else out[:80]


def grab(path):
    for _ in range(3):
        try:
            b = urllib.request.urlopen("http://127.0.0.1:8766/api/left.jpg", timeout=15).read()
            if len(b) > 5000:
                open(path, "wb").write(b)
                return len(b)
        except Exception:
            time.sleep(1)
    return 0


if __name__ == "__main__":
    print("before", grab("/tmp/h_before.jpg"), flush=True)
    print("up", head(0.6), flush=True)
    time.sleep(3.5)
    print("after_up", grab("/tmp/h_up.jpg"), flush=True)
    print("down", head(-0.6), flush=True)
    time.sleep(3.5)
    print("after_down", grab("/tmp/h_down.jpg"), flush=True)
    print("level", head(0.0), flush=True)
    print("DONE", flush=True)
