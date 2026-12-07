#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""判断某个表情是否真动肢体：同时采 servo / imu / odometry，对比播放前后。"""
import json
import os
import re
import subprocess
import sys
import threading
import time

ENV = dict(os.environ)
ENV.update({
    "ZENOH_SESSION_CONFIG_URI": "/opt/vita/aorta/edu/edu_session.json5",
    "RMW_IMPLEMENTATION": "rmw_zenoh_cpp",
    "ROS_DOMAIN_ID": "178", "ROS_LOCALHOST_ONLY": "1",
    "PATH": "/opt/vita/aorta/bin:" + ENV.get("PATH", ""),
})
TOPICS = ["/lowlevel/servo_status", "/imu_raw", "/odometry"]


def capture(tag, secs):
    procs = []
    for t in TOPICS:
        f = open("/tmp/paw_%s_%s.txt" % (tag, t.strip("/").replace("/", "_")), "w")
        p = subprocess.Popen(["aorta", "topic", "echo", t], stdout=f,
                             stderr=subprocess.STDOUT, env=ENV)
        procs.append((p, f))
    time.sleep(secs)
    for p, f in procs:
        p.terminate()
        try:
            p.wait(timeout=4)
        except Exception:
            p.kill()
        f.close()


def nums(path, keys):
    txt = open(path, encoding="utf-8", errors="replace").read()
    out = {}
    for k in keys:
        v = [float(x) for x in re.findall(r'\b%s:\s*([-\d.eE]+)' % k, txt)]
        if v:
            out[k] = (min(v), max(v), max(v) - min(v), len(v))
    return out


def joints(path):
    txt = open(path, encoding="utf-8", errors="replace").read()
    out = {}
    for m in re.finditer(r'joint_name:\s*"([^"]+)"[\s\S]{0,200}?joint_current_angle:\s*([-\d.eE]+)', txt):
        out.setdefault(m.group(1), []).append(float(m.group(2)))
    return {k: (min(v), max(v), max(v) - min(v), len(v)) for k, v in out.items()}


def report(tag):
    base = "/tmp/paw_%s_" % tag
    j = joints(base + "lowlevel_servo_status.txt")
    imu = nums(base + "imu_raw.txt", ["roll", "pitch", "yaw", "angular_velocity_x",
                                      "angular_velocity_y", "linear_acceleration_z"])
    od = nums(base + "odometry.txt", ["x", "y", "z", "yaw", "pitch", "roll"])
    print("--- %s ---" % tag)
    for k, v in sorted(j.items(), key=lambda x: -x[1][2]):
        print("  joint %-18s span=%.4f [%.4f,%.4f] n=%d" % (k, v[2], v[0], v[1], v[3]))
    for name, d in (("imu", imu), ("odom", od)):
        for k, v in sorted(d.items(), key=lambda x: -x[1][2])[:6]:
            print("  %s %-22s span=%.4f [%.4f,%.4f] n=%d" % (name, k, v[2], v[0], v[1], v[3]))
    return j, imu, od


def play(mode):
    body = json.dumps({"target_state": 1, "req_id": "paw%d" % mode, "pre_check": False,
                       "mode": mode, "duration_ms": -1})
    r = subprocess.run(["aorta", "service", "call", "/display_node/play_emotion", body],
                       capture_output=True, text=True, env=ENV, timeout=30)
    for line in (r.stdout + r.stderr).splitlines():
        if "message:" in line:
            print("  play(%d) -> %s" % (mode, line.split("message:", 1)[1].strip()))


if __name__ == "__main__":
    mode = int(sys.argv[1]) if len(sys.argv) > 1 else 51
    print("=== 基线 4s ===", flush=True)
    capture("base", 4)
    report("base")
    print("=== 播放 mode=%d，采样 10s ===" % mode, flush=True)
    play(mode)
    capture("play", 10)
    report("play")
