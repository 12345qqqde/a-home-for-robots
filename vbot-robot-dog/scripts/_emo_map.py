#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探明 play_emotion 的 mode 到底对应哪个视频（用 pre_check 尽量不真播）。"""
import json
import os
import subprocess
import sys

ENV = dict(os.environ)
ENV.update({
    "ZENOH_SESSION_CONFIG_URI": "/opt/vita/aorta/edu/edu_session.json5",
    "RMW_IMPLEMENTATION": "rmw_zenoh_cpp",
    "ROS_DOMAIN_ID": "178", "ROS_LOCALHOST_ONLY": "1",
    "PATH": "/opt/vita/aorta/bin:" + ENV.get("PATH", ""),
})

MODES = [int(x) for x in sys.argv[1:]] or [20, 21, 22, 32, 34, 42, 48, 49, 51, 88, 104]
for m in MODES:
    body = json.dumps({"target_state": 1, "req_id": "map%d" % m, "pre_check": True,
                       "mode": m, "duration_ms": 1})
    r = subprocess.run(["aorta", "service", "call", "/display_node/play_emotion", body],
                       capture_output=True, text=True, env=ENV, timeout=30)
    msg = ""
    for line in (r.stdout + r.stderr).splitlines():
        if "message:" in line:
            msg = line.split("message:", 1)[1].strip().strip('",')
    print("mode=%-4d -> %s" % (m, msg), flush=True)
