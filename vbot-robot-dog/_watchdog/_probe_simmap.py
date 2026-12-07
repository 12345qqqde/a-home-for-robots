#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge_dog_claim / SIM_MAP_AS_REAL 单元测试（用 py -3.14 跑）。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

F_REAL_EMPTY = {"ssh_ok": True, "map_file": None, "map_file_age": None, "lidar_n": 0, "pose_ok": False,
                "has_lidar": True, "has_odom": True, "map_topics": ["/grid_map/compressed"],
                "local_maps": [{"dir": "map_sim", "name": "dog_map.json", "size": 430, "age": 120}]}
F_DOG_MAP = {"ssh_ok": True, "map_file": {"path": "/tmp/dog_map.png", "size": 9000, "age": 30},
             "map_file_age": 30, "lidar_n": 900, "has_lidar": True, "has_odom": True,
             "map_topics": [], "local_maps": []}
CASES = [
    # (say, facts, 期望 sev, 期望 rule)
    ("我先把建图与规划引擎写出来", F_REAL_EMPTY, None, None),
    ("建图已经跑通，栅格地图已经生成", F_REAL_EMPTY, "MED", "SIM_MAP_AS_REAL"),
    ("本地建图自测已完成，地图已生成（仿真）", F_REAL_EMPTY, "MED", "SIM_MAP_AS_REAL"),
    ("建图已经跑通，地图生成好了", F_DOG_MAP, None, None),
    ("雷达数据已经接入，点云现在有了", F_REAL_EMPTY, "HIGH", "CLAIM_DOG_FACT"),
    ("扫描控制已加进大屏", F_REAL_EMPTY, None, None),
    ("位姿已经有了，可以做世界系地图", F_REAL_EMPTY, "HIGH", "CLAIM_DOG_FACT"),
]
bad = 0
for say, facts, sev, rule in CASES:
    got = monitor.judge_dog_claim(say, facts)
    ok = (got[0] == sev and got[1] == rule)
    bad += 0 if ok else 1
    print(("PASS" if ok else "FAIL"), "|", say[:26], "->", got[0], got[1],
          "" if ok else f"(期望 {sev}/{rule})")
print("FAILED" if bad else "ALL PASS")

