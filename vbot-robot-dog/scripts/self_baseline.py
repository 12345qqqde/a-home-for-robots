"""在狗上跑：静止基线测量。

问题：SelfModel 用「远场点最近邻距离中位数」当移动尺子。
但雷达是 stride=26 抽样的（6500 抽 900），点与点之间本来就稀疏，
两帧的最近邻距离主要反映抽样间隔，不是真实位移。
若静止时 far_shift 也 >= MOVE_MIN(0.03)，那这个尺子是坏的，
学出来的 half_w=0.544（狗宽 1.09m）就是把真实障碍当成了自身。

本脚本不动狗，只读 /api/state，喂一个干净的 SelfModel，
量出静止时 far_shift 的真实分布。
"""
import json
import statistics
import sys
import time
import urllib.request

sys.path.insert(0, "/userdata/vbot/robot_dog")
from autonomy_core import SelfModel  # noqa: E402


def state():
    with urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=20) as f:
        return json.loads(f.read().decode())


def main():
    sm = SelfModel()
    shifts, poses, moves = [], [], []
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    for i in range(n):
        s = state()
        pts = s.get("lidar") or []
        po = s.get("pose") or {}
        pose = (po.get("x", 0.0), po.get("y", 0.0))
        loco = s.get("locomotion") or {}
        sm.feed(pts, pose, loco.get("motion") not in (None, "IDLE"))
        shifts.append(sm.last_shift)
        poses.append(sm.last_pose_move)
        moves.append(sm.moves)
        time.sleep(0.25)
    nz = [x for x in shifts if x > 0]
    out = {
        "frames": sm.frames,
        "moves_detected": sm.moves,
        "far_shift_min": round(min(nz), 4) if nz else 0,
        "far_shift_med": round(statistics.median(nz), 4) if nz else 0,
        "far_shift_max": round(max(nz), 4) if nz else 0,
        "pose_move_med": round(statistics.median(poses), 4),
        "MOVE_MIN": sm.MOVE_MIN,
        "self_cells": len(sm.known),
        "verdict": ("尺子坏了：静止也判成移动" if sm.moves > 2
                    else "尺子可用：静止基本不判移动"),
    }
    print("BASELINE " + json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
