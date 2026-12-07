#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用中位数/分位数判断身体是否真动（odom 有离群值，span 不可信）。"""
import json
import os
import re
import statistics as st
import subprocess
import sys
import time

ENV = dict(os.environ)
ENV.update({
    "ZENOH_SESSION_CONFIG_URI": "/opt/vita/aorta/edu/edu_session.json5",
    "RMW_IMPLEMENTATION": "rmw_zenoh_cpp",
    "ROS_DOMAIN_ID": "178", "ROS_LOCALHOST_ONLY": "1",
    "PATH": "/opt/vita/aorta/bin:" + ENV.get("PATH", ""),
})


def cap(tag, secs, topics):
    ps = []
    for t in topics:
        f = open("/tmp/b_%s_%s.txt" % (tag, t.strip("/").replace("/", "_")), "w")
        ps.append((subprocess.Popen(["aorta", "topic", "echo", t], stdout=f,
                                    stderr=subprocess.STDOUT, env=ENV), f))
    time.sleep(secs)
    for p, f in ps:
        p.terminate()
        try:
            p.wait(timeout=4)
        except Exception:
            p.kill()
        f.close()


def stats(path, keys):
    txt = open(path, encoding="utf-8", errors="replace").read()
    out = {}
    for k in keys:
        v = [float(x) for x in re.findall(r'\b%s:\s*([-\d.eE]+)' % k, txt)]
        if len(v) > 3:
            v.sort()
            out[k] = (st.median(v), v[int(len(v) * .1)], v[int(len(v) * .9)], len(v))
    return out


def rep(tag, topics):
    print("--- %s ---" % tag)
    for t in topics:
        p = "/tmp/b_%s_%s.txt" % (tag, t.strip("/").replace("/", "_"))
        keys = ["z", "pitch", "roll", "x", "y"] if "odometry" in t else \
               ["roll", "pitch", "yaw", "linear_acceleration_z", "angular_velocity_y"]
        for k, v in stats(p, keys).items():
            print("  %-12s %-22s med=%.4f p10=%.4f p90=%.4f n=%d" % (t, k, v[0], v[1], v[2], v[3]))


def play(mode):
    body = json.dumps({"target_state": 1, "req_id": "b%d" % mode, "pre_check": False,
                       "mode": mode, "duration_ms": -1})
    r = subprocess.run(["aorta", "service", "call", "/display_node/play_emotion", body],
                       capture_output=True, text=True, env=ENV, timeout=30)
    for line in (r.stdout + r.stderr).splitlines():
        if "message:" in line:
            print("  play(%d) -> %s" % (mode, line.split("message:", 1)[1].strip()), flush=True)


if __name__ == "__main__":
    mode = int(sys.argv[1]) if len(sys.argv) > 1 else 49
    T = ["/odometry", "/imu_raw"]
    print("=== 全部话题（找腿部关节）===", flush=True)
    r = subprocess.run(["aorta", "topic", "list"], capture_output=True, text=True, env=ENV, timeout=30)
    print("\n".join(l for l in r.stdout.splitlines() if l.strip())[:1800], flush=True)
    print("=== 基线 5s ===", flush=True)
    cap("base", 5, T)
    rep("base", T)
    print("=== 播放 mode=%d，采样 12s ===" % mode, flush=True)
    play(mode)
    cap("play", 12, T)
    rep("play", T)
