#!/usr/bin/env python3
"""抬头实证：head_action 前后对比头部状态话题 + 头部相机画面差异。"""
import json
import re
import subprocess
import time
import urllib.request

AORTA = "/opt/vita/aorta/bin/aorta"


def run(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return "ERR %s" % type(e).__name__


def head(pitch, yaw=0.0, ms=2500):
    payload = {"target_state": 1, "mode": 0, "req_id": "hp%d" % int(time.time() * 1000),
               "pre_check": False, "action_path": "", "duration_ms": ms,
               "loop_enabled": False, "playback_rate": 1.0,
               "target_angles": [float(pitch), float(yaw)]}
    out = run([AORTA, "service", "call", "/locomotion/head_action",
               json.dumps(payload, ensure_ascii=False)], timeout=25)
    m = re.search(r"status:\s*\"?([A-Z_]+)", out)
    msg = re.search(r'message:\s*"([^"]*)"', out)
    return (m.group(1) if m else "?"), (msg.group(1) if msg else out[:80])


def frame():
    try:
        return urllib.request.urlopen("http://127.0.0.1:8766/api/left.jpg", timeout=12).read()
    except Exception:
        return b""


def diff(a, b):
    if not a or not b:
        return -1
    n = min(len(a), len(b))
    # JPEG 字节差异对画面变化很敏感，够用做「动没动」的判据
    step = max(1, n // 20000)
    sa = a[::step]
    sb = b[::step]
    m = min(len(sa), len(sb))
    return sum(abs(sa[i] - sb[i]) for i in range(m)) / float(m)


def head_status(sec=2):
    out = run([AORTA, "topic", "echo", "/locomotion/head_status"], timeout=sec + 5)
    nums = re.findall(r"(-?\d+\.\d+)", out)
    return out[:400], nums[:12]


if __name__ == "__main__":
    st, nums = head_status()
    print("HEAD_STATUS_RAW", st.replace("\n", " ")[:300], flush=True)
    base = frame()
    print("base frame bytes", len(base), flush=True)
    for p in (0.5, -0.5, 0.0):
        s, m = head(p)
        print("CALL pitch=%+.2f -> %s / %s" % (p, s, m), flush=True)
        time.sleep(2.6)
        f = frame()
        print("  frame bytes %d  diff_vs_base %.2f" % (len(f), diff(base, f)), flush=True)
        st2, n2 = head_status(1)
        print("  head_status nums", n2[:8], flush=True)
    print("DONE", flush=True)
