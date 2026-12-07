# -*- coding: utf-8 -*-
"""验收三件事：
  1) /api/brief 点云是实时的（每拍内容都变，且带 age）
  2) /api/cloud 三维点云按帧龄淡出，老帧到期被丢弃（不是累积）
  3) 本地导航确实朝"净空最大"的方向出动作
"""
import json
import time
import urllib.request
import hashlib
import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
B = "http://127.0.0.1:8770"


def get(p, timeout=12):
    with urllib.request.urlopen(B + p, timeout=timeout) as r:
        return r.read()


print("=== 1) 二维点云新鲜度（/api/live，本地缓存不穿隧道）===")
hs = []
for i in range(5):
    t0 = time.time()
    b = json.loads(get("/api/live"))
    dt = time.time() - t0
    lid = b.get("lidar") or []
    h = hashlib.md5(json.dumps(lid[:60]).encode()).hexdigest()[:8]
    hs.append(h)
    print(f"  {dt*1000:5.0f}ms  {len(lid)} 点  age={b.get('age_s',{}).get('lidar')}s  hash={h}")
    time.sleep(0.4)
live_ok = len(set(hs)) > 1
print("  点云每拍在变:", live_ok)

print("=== 2) 三维点云帧龄（/api/cloud）===")
snaps = []
for i in range(5):
    c = json.loads(get("/api/cloud"))
    fr = c.get("frames") or []
    ages = [f["age"] for f in fr]
    snaps.append((c.get("n"), len(fr), max(ages) if ages else 0))
    print(f"  {c.get('n')} 点 / {len(fr)} 帧  帧龄 {ages[:3]}...{ages[-2:] if len(ages)>3 else ''}")
    time.sleep(0.8)
ttl_ok = all(s[2] <= 4.05 for s in snaps)
grow_ok = snaps[-1][1] <= 18
print("  最老帧不超过 4s:", ttl_ok, " 帧数有上限:", grow_ok)

print("=== 3) 导航是否朝净空最大方向 ===")
import dog_nav as DNav
b = json.loads(get("/api/live"))
lid = b.get("lidar") or []
prof = DNav.clearance_profile(lid)
best = max(range(len(prof)), key=lambda i: prof[i])
ang = math.radians(best * 360.0 / len(prof))
act = DNav.gap_action(lid, 1.20, 0.80, None, None)
print(f"  剖面最开阔: {best*360.0/len(prof):.0f}°  净空 {prof[best]:.2f}m")
print(f"  导航给出的动作: {act}")
nav_ok = act is not None
if act:
    a = act.get("action")
    if a in ("turn_left", "turn_right"):
        want = act.get("angle", 0)
        same = (want > 0 and ang > 0) or (want < 0 and ang < 0) or abs(ang) < 0.3
        print(f"  转向方向与最开阔方向一致: {same}")
        nav_ok = same
    else:
        print(f"  直接前进，正前净空 {prof[0]:.2f}m")

print("RESULT", "PASS" if (live_ok and ttl_ok and grow_ok and nav_ok) else "FAIL")