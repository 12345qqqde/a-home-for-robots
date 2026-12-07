#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""量「电机到底动没动」的 IMU 特征，为替换后撤门槛提供实测依据。

只读，不发任何速度指令，不改代码。
每 0.5s 一个窗口，打印：命令 out / 位姿位移 / IMU 峰值与波动 / BMS 电流，
好看出「命令在动+电机真动」与「命令在动+电机没动」在 IMU 上能不能分开。
"""
import json
import math
import time
import urllib.request

DOG = "http://127.0.0.1:8766"


def get(p, timeout=4):
    try:
        return json.loads(urllib.request.urlopen(DOG + p, timeout=timeout).read())
    except Exception:
        return None


def main(span=45.0, win=0.5):
    t0 = time.time()
    rows = []
    last_pose = None
    last_bucket = None
    bucket = None

    while time.time() - t0 < span:
        st = get("/api/state")
        au = get("/api/auto")
        if not st or not au:
            time.sleep(0.1)
            continue
        now = time.time()
        idx = int((now - t0) / win)
        pose = st.get("pose") or {}
        hist = st.get("imu_hist") or []
        bms = st.get("bms_cur_hist") or []
        out = au.get("out") or [0.0, 0.0]
        rec = au.get("recover")

        if bucket is None or idx != last_bucket:
            if bucket is not None:
                rows.append(bucket)
            bucket = {"t": round(now - t0, 1), "imu": [], "cur": [],
                      "out": out, "pose0": (pose.get("x"), pose.get("y"),
                                            pose.get("yaw")),
                      "recover": bool(rec), "front": au.get("front")}
            last_bucket = idx
        for h in hist[-20:]:
            # imu_hist 的元素是 [t, a]（实测：[[1796610783.19, 1.021], ...]）
            a = h[1] if isinstance(h, (list, tuple)) and len(h) > 1 else (
                h.get("a") if isinstance(h, dict) else None)
            if a is not None:
                bucket["imu"].append(float(a))
        for c in bms[-2:]:
            # bms_cur_hist 的元素是 [t, |current_ma|]（实测：[[1796610766.4, 2850], ...]）
            v = c[1] if isinstance(c, (list, tuple)) and len(c) > 1 else (
                c.get("current_ma") if isinstance(c, dict) else None)
            if v is not None:
                bucket["cur"].append(abs(float(v)))
        bucket["pose1"] = (pose.get("x"), pose.get("y"), pose.get("yaw"))
        time.sleep(0.12)

    if bucket:
        rows.append(bucket)

    print("%-6s %-16s %-9s %-9s %-9s %-8s %-8s %s" % (
        "t", "out(vx,wz)", "位移m", "转°", "imu_max", "imu_pp", "|cur|", "后撤"))
    print("-" * 92)
    for r in rows:
        if not r["imu"]:
            continue
        p0, p1 = r["pose0"], r.get("pose1") or r["pose0"]
        try:
            dm = math.hypot((p1[0] or 0) - (p0[0] or 0), (p1[1] or 0) - (p0[1] or 0))
            dy = math.degrees((p1[2] or 0) - (p0[2] or 0))
            dy = (dy + 180) % 360 - 180
        except Exception:
            dm, dy = 0.0, 0.0
        imax = max(r["imu"])
        ipp = max(r["imu"]) - min(r["imu"])
        cur = max(r["cur"]) if r["cur"] else 0.0
        print("%-6.1f %-16s %-9.3f %-9.1f %-9.3f %-8.3f %-8.0f %s" % (
            r["t"], "(%.2f,%.2f)" % (r["out"][0], r["out"][1]),
            dm, dy, imax, ipp, cur, "是" if r["recover"] else ""))


if __name__ == "__main__":
    import sys
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 45.0)
