# -*- coding: utf-8 -*-
"""用狗此刻的真实点云离线回放 L0：拔线后朝出口走，会不会被闸拦？

不动狗。只读 /api/state 的 lidar + pose，喂给本地 Autonomy._tick_l0，
看它每一拍输出什么、哪个闸在计数。这是「拔线后能不能走通」的预演。

用法：
  python scripts\replay_now.py                 # 自动取最深的出口方位
  python scripts\replay_now.py -120            # 指定机身系方位（度）
  python scripts\replay_now.py -120 2.5        # 方位 + 目标距离
"""
import json
import math
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC

BASE = "http://127.0.0.1:8766"
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path):
    return json.loads(op.open(BASE + path, timeout=12).read())


class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)
        self.n = 0

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)
        self.n += 1


s = get("/api/state")
pts = s.get("lidar") or []
pose = s.get("pose") or {}
loco = s.get("locomotion") or {}
bms = s.get("bms") or {}
print("现场: pose x=%.3f y=%.3f yaw=%.1f°  posture=%s  lidar=%d 点"
      % (pose.get("x", 0), pose.get("y", 0), math.degrees(pose.get("yaw", 0)),
         loco.get("posture"), len(pts)))
print("bms: charge_state=%s current_ma=%s soc=%s"
      % (bms.get("charge_state"), bms.get("current_ma"), bms.get("soc")))


def corridor_depth(heading, half, body):
    ch, sh = math.cos(heading), math.sin(heading)
    best = 6.0
    for x, y, r, _ in body:
        lon_p = x * ch + y * sh
        lat_p = -x * sh + y * ch
        if lon_p < 0.3 or abs(lat_p) > half:
            continue
        if lon_p < best:
            best = lon_p
    return best


SELF_MASK = 0.55
body = []
for p in pts:
    x, y = float(p[0]), float(p[1])
    r = math.hypot(x, y)
    if r >= SELF_MASK:
        body.append((x, y, r, math.atan2(y, x)))

HALF_WALK = 0.1695 + 0.05
if len(sys.argv) > 1:
    body_deg = float(sys.argv[1])
    print("\n指定机身方位 %+.0f°" % body_deg)
else:
    cand = sorted(((corridor_depth(math.radians(d), HALF_WALK, body), d)
                   for d in range(-180, 180, 10)), reverse=True)
    body_deg = cand[0][1]
    print("\n最深出口方位: %+d°（深度 %.2fm）；次深 %+d° %.2fm"
          % (cand[0][1], cand[0][0], cand[1][1], cand[1][0]))

goal_d = float(sys.argv[2]) if len(sys.argv) > 2 else 2.5
yaw = pose.get("yaw", 0.0)
w = yaw + math.radians(body_deg)
gx = pose.get("x", 0.0) + goal_d * math.cos(w)
gy = pose.get("y", 0.0) + goal_d * math.sin(w)
print("目标: 世界 (%.3f, %.3f)，距 %.1fm，机身方位 %+.0f°" % (gx, gy, goal_d, body_deg))

# ---- 搭一个和狗上一致的 SH ----
SH = {
    "lock": threading.Lock(),
    "lidar": pts,
    "ts": {"lidar": time.time(), "odom": time.time()},
    "pose": dict(pose),
    "locomotion": dict(loco),
    "bms": dict(bms),
    "imu": {}, "imu_hist": [],
}
vel = FakeVel()
logs = []
a = AC.Autonomy(SH, lambda: vel, log=lambda m: logs.append(m))
a.start(goal=[gx, gy], src="replay")
a.ensure_threads()

print("\n--- 回放 40 拍（每拍刷新时间戳，位姿固定=不动狗）---")
print(" 拍  vx      wz     front  corridor  in_pass  闸门计数")
for i in range(40):
    SH["ts"] = {"lidar": time.time(), "odom": time.time()}
    a.last_cmd = time.time()
    try:
        a._tick_l0(time.time())
    except Exception as e:
        print("  L0 异常: %s: %s" % (type(e).__name__, e))
        break
    if i % 4 == 0 or i == 39:
        vx, _, wz = vel.last
        st = a.stats()
        blk = {k: v for k, v in (st.get("block") or {}).items() if v}
        print("  %2d  %+.3f  %+.3f  %-5s  %-8s  %-6s  %s"
              % (i, vx, wz, st.get("front"), st.get("corridor"),
                 st.get("in_passage"), blk))
    time.sleep(0.05)

st = a.stats()
print("\n--- 结论 ---")
print("L0 跑满 %d 拍，输出 vx=%+.3f wz=%+.3f" % (vel.n, vel.last[0], vel.last[2]))
print("want=%s  out=%s" % (st.get("want"), st.get("out")))
print("闸门计数: %s" % json.dumps(st.get("block"), ensure_ascii=False))
print("geom: %s" % json.dumps((st.get("geom") or {}).get("effective"),
                               ensure_ascii=False))
if st.get("want") == [0.0, 0.0]:
    print("→ want 仍是 0：L1 还没选出方向（或 L1 线程没跑起来），见下方日志")
if logs:
    print("\n最近日志:")
    for m in logs[-8:]:
        print("  " + str(m))
