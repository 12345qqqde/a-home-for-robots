# -*- coding: utf-8 -*-
"""临时调试：复现 B1..B4 流程，看 recover 在哪一拍消失。"""
import sys, os, math, time, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "robot_dog", "robot_dog"))
import autonomy_core as AC


class FakeVel:
    def __init__(self):
        self.last = (0.0, 0.0, 0.0)

    def update(self, vx=0.0, vy=0.0, wz=0.0):
        self.last = (vx, vy, wz)


def cloud(pts):
    return [(x, y, 0.0, math.hypot(x, y)) for x, y in pts]


class H:
    def __init__(self):
        self.SH = {"lock": threading.Lock(), "lidar": [], "ts": {}, "pose": {},
                   "locomotion": {"posture": "STANDING", "motion": "IDLE"},
                   "bms": {"charge_state": "IDLE", "current_ma": -2000.0},
                   "imu": {}, "imu_hist": []}
        self.vel = FakeVel()
        self.logs = []
        self.a = AC.Autonomy(self.SH, lambda: self.vel, log=lambda s: self.logs.append(s))
        self._pts = []

    def set_pts(self, pts):
        self._pts = pts
        self.SH["lidar"] = list(pts)
        self.SH["ts"] = {"lidar": time.time(), "odom": time.time()}
        self.SH["pose"] = {"x": 0.0, "y": 0.0, "yaw": 0.0}

    def tick(self, ext=(0.0, 0.0), raw=True, tag=""):
        self.a.external = True
        self.a.auto = False
        self.a.raw_mode = raw
        self.a.ext_cmd = ext
        self.a.last_cmd = time.time()
        self.SH["ts"] = {"lidar": time.time(), "odom": time.time()}
        t = time.time()
        self.a._tick_l0(t)
        rc = self.a.recover
        print("%-8s now=%.3f recover=%s t0=%s until=%s probe_t=%s checked=%s "
              "shift=%s verified=%s stalled=%s block=%s"
              % (tag, t, rc is not None,
                 round(rc["t0"], 3) if rc else None,
                 round(rc["until"], 3) if rc else None,
                 round(rc["probe"]["t"], 3) if rc and rc.get("probe") else None,
                 (rc or {}).get("checked"), (rc or {}).get("shift"),
                 (rc or {}).get("verified"), (rc or {}).get("stalled"),
                 {k: v for k, v in self.a.block.items() if v}))
        return self.vel.last[0], self.vel.last[2]


def open_field():
    return cloud([(3.0, 0.0), (2.5, 1.0), (2.5, -1.0), (-2.0, 0.0), (-1.5, 0.8)])


def open_field_far():
    return cloud([(3.0, 0.0), (2.6, 1.2), (2.6, -1.2), (2.2, 0.4), (2.2, -0.4),
                  (-2.0, 0.0), (-1.8, 0.9), (-1.8, -0.9), (-2.4, 0.3), (-2.4, -0.3)])


def wall_front(d):
    return cloud([(d, 0.0), (d, 0.2), (d, -0.2), (-2.0, 0.0), (-1.5, 0.6)])


h = H()
h.set_pts(wall_front(0.30))
h.a._enter_recover(time.time(), h._pts, "test", min_s=0.0)
h.tick(ext=(0.20, 0.0), tag="B1")
h.tick(ext=(0.20, 0.0), tag="B2")
h.set_pts(open_field())
h.tick(ext=(0.20, 0.0), tag="B3")
h.set_pts(open_field_far())
h.tick(ext=(0.20, 0.0), tag="B4a")
base = open_field_far()
h.set_pts([(x + 0.08, y, z, r) for x, y, z, r in base])
rc = h.a.recover
rc["probe"]["t"] -= AC.BACK_STALL_CHECK_S + 0.05
h.tick(ext=(0.20, 0.0), tag="B4b")
print("logs:", h.logs)
