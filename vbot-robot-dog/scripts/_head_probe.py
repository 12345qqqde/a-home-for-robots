#!/usr/bin/env python3
"""实测 /locomotion/head_action 能不能真的抬头：读 servo 前后对比。"""
import json
import re
import subprocess
import sys
import time

AORTA = "/opt/vita/aorta/bin/aorta"


def run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return "ERR %s: %s" % (type(e).__name__, e)


def servo(seconds=1.2):
    out = run([AORTA, "topic", "echo", "/lowlevel/servo_status", "--once"], timeout=8)
    if "head_pitch" not in out:
        out = run([AORTA, "topic", "echo", "/lowlevel/servo_status"], timeout=int(seconds) + 6)
    vals = {}
    for k in ("head_pitch", "head_yaw"):
        m = re.findall(k + r"['\"]?\s*[:=]\s*(-?[\d.]+)", out)
        if m:
            vals[k] = [float(x) for x in m]
    return vals, out[:300]


def head(pitch, yaw=0.0, ms=2000, pre=False):
    payload = {"target_state": 1, "mode": 0, "req_id": "probe%d" % int(time.time()),
               "pre_check": bool(pre), "action_path": "", "duration_ms": ms,
               "loop_enabled": False, "playback_rate": 1.0,
               "target_angles": [float(pitch), float(yaw)]}
    out = run([AORTA, "service", "call", "/locomotion/head_action",
               json.dumps(payload, ensure_ascii=False)], timeout=25)
    return out.strip()[:400]


if __name__ == "__main__":
    v0, raw = servo()
    print("BASE", json.dumps(v0), flush=True)
    if not v0:
        print("RAW", raw, flush=True)
    for p in (0.35, -0.35, 0.6):
        r = head(p)
        print("CALL pitch=%+.2f -> %s" % (p, r), flush=True)
        time.sleep(2.2)
        v1, _ = servo()
        print("AFTER", json.dumps(v1), flush=True)
        if v0.get("head_pitch") and v1.get("head_pitch"):
            a = sum(v0["head_pitch"]) / len(v0["head_pitch"])
            b = sum(v1["head_pitch"]) / len(v1["head_pitch"])
            print("DELTA pitch %+.4f rad (%+.1f deg)" % (b - a, (b - a) * 57.2958), flush=True)
        time.sleep(0.5)
    print("DONE", flush=True)
