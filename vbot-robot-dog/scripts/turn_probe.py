#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""盯着看：L0 发的 wz 到底有没有变成机身转动。

每 1s 打一行：L0 输出的 wz、速度发布器当前值、odom yaw、loco 事件。
回答的问题：out 里有 wz 但 yaw 不变，是厂商拒绝还是我的闸在拦。
"""
import json
import os
import sys
import time
import urllib.request

BASE = os.environ.get("DOG_URL", "http://127.0.0.1:8766")


def get(path, timeout=6):
    with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
        return json.load(r)


def post(path, body, timeout=8):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def main():
    secs = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    gang = float(sys.argv[2]) if len(sys.argv) > 2 else 180.0   # 目标放正后方，逼迫原地转
    st = get("/api/state")
    loco = st.get("locomotion") or {}
    pose = st.get("pose") or {}
    print("起始 posture=%s action=%s yaw=%.1f°" % (
        loco.get("posture"), loco.get("current_action"),
        (pose.get("yaw") or 0) * 57.2958))
    if loco.get("posture") != "STANDING":
        print("狗没站着，先跑 scripts\\dog_stand4.sh")
        return 2

    import math
    yaw = pose.get("yaw") or 0.0
    a = yaw + gang * math.pi / 180.0
    gx = (pose.get("x") or 0.0) + 2.5 * math.cos(a)
    gy = (pose.get("y") or 0.0) + 2.5 * math.sin(a)
    print("目标 (%.2f, %.2f) = 机身 %+.0f° 方向 2.5m" % (gx, gy, gang))
    print("启动:", post("/api/auto/start", {"goal": [gx, gy], "src": "probe"}))

    seen = set()
    t0 = time.time()
    try:
        while time.time() - t0 < secs:
            time.sleep(1.0)
            try:
                a_ = get("/api/auto")
                s_ = get("/api/state")
            except Exception as e:
                print("  读失败: %s" % e)
                continue
            p = s_.get("pose") or {}
            v = a_.get("vel") or {}
            out = a_.get("out") or [0, 0]
            ll = s_.get("loco_log") or []
            print("t=%4.1f yaw=%+7.2f° out_wz=%+.3f vel_cur=%s alive=%s blk=%s" % (
                time.time() - t0, (p.get("yaw") or 0) * 57.2958, out[1],
                v.get("cur"), v.get("thread_alive"),
                {k: a_.get("block", {}).get(k) for k in
                 ("front", "hard", "panic", "turn", "deadman", "stall_hold")
                 if a_.get("block", {}).get(k)}))
            for e in ll:
                key = json.dumps(e, ensure_ascii=False, sort_keys=True)
                if key not in seen:
                    seen.add(key)
                    print("   loco_event: %s" % key[:220])
    finally:
        print("停:", post("/api/auto/stop", {}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
