#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""诊断：厂商到底执行不执行 /vel_cmd。

L0 已经发出 wz=+0.45 持续 25s，机身 yaw 一度没变（turn_probe.py 实测）。
这里分三种指令各发几秒，看机身 yaw / 位移怎么变：
  A 纯旋转      vx=0.00 wz=+0.30
  B 小弧线      vx=0.08 wz=+0.30
  C 纯前进      vx=0.12 wz=0.00
只做诊断，不改任何代码。用 raw 直通（关掉我的虚拟雷达闸），
所以这不是"替狗开路"，是量厂商通道的响应。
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


def snap():
    s = get("/api/state")
    p = s.get("pose") or {}
    return (p.get("x") or 0.0, p.get("y") or 0.0,
            (p.get("yaw") or 0.0) * 57.2958)


def main():
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    post("/api/auto/stop", {})
    post("/api/vel/stop", {})
    time.sleep(1.0)
    st = get("/api/state")
    loco = st.get("locomotion") or {}
    print("posture=%s motion=%s action=%s source=%s" % (
        loco.get("posture"), loco.get("motion"),
        loco.get("current_action"), loco.get("source")))
    if loco.get("posture") != "STANDING":
        print("狗没站着，先跑 scripts\\dog_stand4.sh")
        return 2

    cases = [("A 纯旋转 vx=0.00 wz=+0.30", 0.00, 0.30),
             ("B 小弧线 vx=0.08 wz=+0.30", 0.08, 0.30),
             ("C 纯前进 vx=0.12 wz=0.00", 0.12, 0.00)]
    for name, vx, wz in cases:
        x0, y0, yaw0 = snap()
        post("/api/vel", {"vx": vx, "wz": wz, "raw": True,
                          "override_charge": True})
        t0 = time.time()
        last = None
        while time.time() - t0 < secs:
            time.sleep(0.5)
            try:
                x, y, yaw = snap()
                last = (x, y, yaw)
            except Exception:
                pass
        post("/api/vel/stop", {})
        time.sleep(1.5)
        x1, y1, yaw1 = last if last else snap()
        print("%-28s d_xy=%.3fm  d_yaw=%+7.2f°  (yaw %.1f → %.1f)" % (
            name, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5,
            yaw1 - yaw0, yaw0, yaw1))
    try:
        a = get("/api/auto")
        print("vel:", json.dumps(a.get("vel"), ensure_ascii=False))
    except Exception as e:
        print("读 /api/auto 失败:", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
