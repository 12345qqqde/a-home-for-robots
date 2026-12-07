#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对比 servo_status：判断某个表情是纯屏幕动画还是真动肢体。"""
import json
import os
import re
import subprocess
import sys
import time

ENV = dict(os.environ)
ENV.update({
    "ZENOH_SESSION_CONFIG_URI": "/opt/vita/aorta/edu/edu_session.json5",
    "RMW_IMPLEMENTATION": "rmw_zenoh_cpp",
    "ROS_DOMAIN_ID": "178",
    "ROS_LOCALHOST_ONLY": "1",
    "PATH": "/opt/vita/aorta/bin:" + ENV.get("PATH", ""),
})


def parse(path):
    """从 aorta topic echo 文本里抽出每条消息的 joint_name -> current_angle。"""
    txt = open(path, encoding="utf-8", errors="replace").read()
    out = {}
    for m in re.finditer(r'joint_name:\s*"([^"]+)"[\s\S]{0,200}?joint_current_angle:\s*([-\d.eE]+)', txt):
        out.setdefault(m.group(1), []).append(float(m.group(2)))
    return out


def rng(d):
    return {k: (min(v), max(v), max(v) - min(v), len(v)) for k, v in d.items()}


def show(tag, d):
    r = rng(d)
    print("--- %s (%d joints) ---" % (tag, len(r)))
    for k in sorted(r, key=lambda x: -r[x][2]):
        lo, hi, span, n = r[k]
        print("  %-22s span=%.4f  [%.4f, %.4f]  n=%d" % (k, span, lo, hi, n))


def capture(path, secs):
    with open(path, "w") as f:
        p = subprocess.Popen(["aorta", "topic", "echo", "/lowlevel/servo_status"],
                             stdout=f, stderr=subprocess.STDOUT, env=ENV)
        time.sleep(secs)
        p.terminate()
        try:
            p.wait(timeout=5)
        except Exception:
            p.kill()


def play(mode):
    body = json.dumps({"target_state": 1, "req_id": "probe%d" % mode,
                       "pre_check": False, "mode": mode, "duration_ms": -1})
    r = subprocess.run(["aorta", "service", "call", "/display_node/play_emotion", body],
                       capture_output=True, text=True, env=ENV, timeout=30)
    for line in (r.stdout + r.stderr).splitlines():
        if "message" in line or "status" in line:
            print("  play(%d): %s" % (mode, line.strip()))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "analyze":
        show("before", parse("/tmp/servo_before.txt"))
        show("during(mode34)", parse("/tmp/servo_during.txt"))
        sys.exit(0)

    mode = int(sys.argv[1]) if len(sys.argv) > 1 else 51
    print("=== 基线 4s ===")
    capture("/tmp/sv_base.txt", 4)
    show("baseline", parse("/tmp/sv_base.txt"))
    print("=== 播放 mode=%d 并采样 9s ===" % mode)
    play(mode)
    capture("/tmp/sv_play.txt", 9)
    show("playing", parse("/tmp/sv_play.txt"))
    b, p = rng(parse("/tmp/sv_base.txt")), rng(parse("/tmp/sv_play.txt"))
    print("=== 变化最大的关节（播放中跨度 - 基线跨度）===")
    delta = sorted(((k, p[k][2] - b.get(k, (0, 0, 0, 0))[2]) for k in p), key=lambda x: -x[1])
    for k, d in delta[:10]:
        print("  %-22s delta_span=%+.4f" % (k, d))
