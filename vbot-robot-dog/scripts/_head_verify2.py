#!/usr/bin/env python3
"""抬头实证 v2：直接读 /lowlevel/servo_status 的 head_pitch 真实角度（长超时）。"""
import json
import re
import subprocess
import time

AORTA = "/opt/vita/aorta/bin/aorta"


def run(cmd, timeout):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return "ERR %s" % type(e).__name__


def servo(sec=12):
    out = run([AORTA, "topic", "echo", "/lowlevel/servo_status"], timeout=sec)
    pitch = [float(x) for x in re.findall(r"head_pitch['\"]?\s*[:=]\s*(-?[\d.]+)", out)]
    yaw = [float(x) for x in re.findall(r"head_yaw['\"]?\s*[:=]\s*(-?[\d.]+)", out)]
    if not pitch:
        pitch = [float(x) for x in re.findall(r"pitch['\"]?\s*[:=]\s*(-?[\d.]+)", out)]
    return pitch, yaw, out[:200]


def head(pitch, ms=3000):
    payload = {"target_state": 1, "mode": 0, "req_id": "hv%d" % int(time.time() * 1000),
               "pre_check": False, "action_path": "", "duration_ms": ms,
               "loop_enabled": False, "playback_rate": 1.0,
               "target_angles": [float(pitch), 0.0]}
    out = run([AORTA, "service", "call", "/locomotion/head_action",
               json.dumps(payload, ensure_ascii=False)], timeout=25)
    m = re.search(r"status:\s*\"?([A-Z_]+)", out)
    return m.group(1) if m else out[:100]


def med(a):
    if not a:
        return None
    b = sorted(a)
    return b[len(b) // 2]


if __name__ == "__main__":
    p0, y0, raw = servo(12)
    print("BASE n=%d pitch_med=%s yaw_med=%s" % (len(p0), med(p0), med(y0)), flush=True)
    if not p0:
        print("RAW", raw.replace("\n", " "), flush=True)
    for target in (0.6, -0.6, 0.0):
        s = head(target)
        print("CALL %+.2f -> %s" % (target, s), flush=True)
        time.sleep(3.2)
        p1, y1, _ = servo(12)
        print("  AFTER n=%d pitch_med=%s (min %s max %s)" % (
            len(p1), med(p1), min(p1) if p1 else None, max(p1) if p1 else None), flush=True)
        if p0 and p1:
            d = med(p1) - med(p0)
            print("  DELTA %+.4f rad = %+.1f deg" % (d, d * 57.2958), flush=True)
    print("DONE", flush=True)
