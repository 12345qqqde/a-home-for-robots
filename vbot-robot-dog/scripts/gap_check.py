# -*- coding: utf-8 -*-
"""只读：拿真机雷达跑一遍净空驱动，看它会朝哪走。不发任何动作。"""
import json
import math
import os
import sys
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "robot_dog", "robot_dog"))
import dog_nav as N  # noqa: E402

DOG = os.environ.get("DOG_URL", "http://127.0.0.1:8766")


def get(path, timeout=20):
    with urllib.request.urlopen(DOG + path, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


st = get("/api/brief")
scan = st.get("lidar") or []
pose = st.get("pose") or {}
print("pose", {k: round(v, 3) for k, v in pose.items() if k in ("x", "y", "yaw")})
print("lidar points", len(scan))
prof = N.clearance_profile(scan)
sm = N._min_filter_ring(prof)
print("\n方向剖面（每 15° 一格，平滑后净空 m）：")
for i in range(0, 72, 3):
    ang = (i + 0.5) / 72 * 360 - 180
    bar = "#" * int(min(sm[i], 8.0) * 4)
    print("  %+6.0f°  %5.2f  %s" % (ang, sm[i], bar))
g = N.best_gap(scan)
print("\n最开阔方向：%+.0f°  净空 %.2fm" % (math.degrees(g["angle"]), g["depth"]))
a = N.gap_action(scan, max_step=0.60, max_turn=0.70)
print("会发的动作：", json.dumps(a and {k: v for k, v in a.items() if k != "gap"},
                              ensure_ascii=False))