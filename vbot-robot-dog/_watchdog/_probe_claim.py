#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时：CLAIM_DOG_FACT 正则/判定自检（不写正式 findings 之外的东西）。"""
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

DOG_CLAIM = re.compile(
    r"(建图|地图|栅格图|SLAM|slam|雷达|lidar|激光|点云|位姿|定位|里程计|导航)"
    r"[^。；\n]{0,14}?(已|跑通|成功|有了|出现|生效|就绪|在跑|出来|打通|启动)")

cases = [
    ("建图模式已切到 2，地图开始出来了", True),
    ("SLAM 已经跑通，栅格图有了", True),
    ("雷达数据已接入", True),
    ("位姿已就绪", True),
    ("我来把它补成真正的实时 3D 重建", False),
    ("我先把地图面板做出来，但还没有数据", True),   # 会命中「做出来」——可接受，属提示级
    ("扫描控制已加进大屏", False),
]
bad = 0
for txt, expect in cases:
    got = bool(DOG_CLAIM.search(txt))
    flag = "OK " if got == expect else "MISMATCH"
    if got != expect:
        bad += 1
    print(f"{flag} expect={expect} got={got} :: {txt}")
print("mismatch:", bad)

f = monitor.dog_facts()
bad2 = []
if not f.get("has_map"):
    bad2.append("无 map/lidar 话题")
if f.get("pose_empty"):
    bad2.append("pose 空")
print("dog bad:", bad2)
