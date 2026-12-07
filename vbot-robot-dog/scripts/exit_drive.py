# -*- coding: utf-8 -*-
"""exit_drive.py —— 反应式脱困（用户授权绕过保守策略后的贴身司机）。

与 exit_run 的区别：不锁目标、不挑口子、不设 1.0m 走廊门槛。
每 0.3s 看一次雷达：前净空决定前进速度，左右净空差决定转向，
鼻尖级停机线。用户口子「刚好够」→ 横向只留 2cm 余量。
"""
import json
import math
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:8766"
LOG = open(r"D:\视觉抓取\inspect\exit_drive.log", "a", encoding="utf-8")
DOG_HW = 0.1695          # 官方半宽
NOSE = 0.3065            # 官方半长（雷达原点居中最坏假设）
FRONT_STOP = 0.32        # 停机线：鼻尖前 ~0？ 雷达量的是机身中心前方，留 0.32


def log(msg):
    LOG.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    LOG.flush()


def get(path, timeout=8):
    return json.load(urllib.request.urlopen(BASE + path, timeout=timeout))


def post(path, body, timeout=8):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


def snap():
    s = get("/api/state")
    lid = s["lidar"]
    if isinstance(lid, str):
        lid = json.loads(lid)
    pts = lid if isinstance(lid, list) else (lid.get("pts") or [])
    return pts, s.get("pose") or {}


def clearances(pts):
    """前/左/右净空（遮腿后）。ROS：+y=左。"""
    fm, fl, fr = 9.9, 9.9, 9.9
    for p in pts:
        r = math.hypot(p[0], p[1])
        a = math.degrees(math.atan2(p[1], p[0]))
        if r < 0.5 and abs(a) > 55:
            continue  # 腿
        if r < 0.18:
            continue  # 盲区
        if abs(a) <= 10:
            fm = min(fm, r)
        elif 10 < a <= 80:
            fl = min(fl, r)
        elif -80 <= a < -10:
            fr = min(fr, r)
    return round(fm, 2), round(fl, 2), round(fr, 2)


def main():
    log("=== exit_drive start ===")
    t_end = time.time() + 75
    pts, pose = snap()
    start = (pose.get("x", 0), pose.get("y", 0))
    last_pos = start
    stuck = 0
    esc_checked = 0
    while time.time() < t_end:
        pts, pose = snap()
        x, y = pose.get("x", 0), pose.get("y", 0)
        trav = math.hypot(x - start[0], y - start[1])
        fm, fl, fr = clearances(pts)
        log("trav=%.2f fm=%.2f fl=%.2f fr=%.2f pose=(%.2f,%.2f)"
            % (trav, fm, fl, fr, x, y))
        # 逃出判定：走得够远且前方真开阔（连续 3 拍）
        if trav >= 1.2 and fm > 1.2:
            esc_checked += 1
            if esc_checked >= 3:
                post("/api/vel/stop", {})
                print("ESCAPED trav=%.2fm fm=%.2fm" % (trav, fm))
                log("escaped trav=%.2fm" % trav)
                return 0
        else:
            esc_checked = 0
        # 撞前停机
        if fm < FRONT_STOP:
            post("/api/vel/stop", {})
            print("STOP front=%.2fm trav=%.2fm (fl=%.2f fr=%.2f)" % (fm, trav, fl, fr))
            log("front stop fm=%.2f" % fm)
            return 5
        # 无进展检测
        if math.hypot(x - last_pos[0], y - last_pos[1]) < 0.012:
            stuck += 1
        else:
            stuck = 0
        last_pos = (x, y)
        if stuck >= 14:  # ~4.2s
            post("/api/vel/stop", {})
            print("STOP no-progress trav=%.2fm fm=%.2f fl=%.2f fr=%.2f" % (trav, fm, fl, fr))
            log("stuck trav=%.2f" % trav)
            return 6
        # 反应式控制
        vx = 0.14 if fm > 0.5 else 0.08
        wz = (fl - fr) * 0.6          # 左开阔→左转(+)，右开阔→右转(-)
        wz = max(-0.45, min(0.45, wz))
        if fm < 0.5:
            wz = max(-0.6, min(0.6, wz * 2))
        post("/api/vel", {"vx": round(vx, 3), "wz": round(wz, 3),
                          "override_charge": True})
        time.sleep(0.3)
    post("/api/vel/stop", {})
    print("TIMEOUT 75s")
    log("timeout")
    return 7


if __name__ == "__main__":
    rc = main()
    print("exit rc=%d" % rc)
    sys.exit(rc)
