#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""临时：dog_facts（ROS2 版）实测 + 声称判定逻辑自检。"""
import sys, os, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

f = monitor.dog_facts(force=True)
print("ssh_ok:", f.get("ssh_ok"), "| err:", f.get("error"))
print("ros2_total:", len(f.get("ros2_topics") or []))
print("map_topics:", f.get("map_topics"))
print("has_map:", f.get("has_map"), "| has_lidar:", f.get("has_lidar"), "| has_odom:", f.get("has_odom"))
print("collector pose_empty:", f.get("pose_empty"), "lidar_empty:", f.get("lidar_empty"), "posture:", f.get("posture"))
print("map_file:", f.get("map_file"), "age:", f.get("map_file_age"))

# 用当前事实模拟三句声称，看会不会误报
cases = [
    "建图模式已切到 2，地图开始出来了",
    "雷达数据已接入，点云有了",
    "位姿已就绪，里程计在跑",
]
for s in cases:
    m = re.search(r"(建图|地图|栅格图|SLAM|slam|雷达|lidar|激光|点云|位姿|定位|里程计|导航)"
                  r"[^。；\n]{0,14}?(已|跑通|成功|有了|出现|生效|就绪|在跑|出来|打通|启动)", s)
    print("匹配:", bool(m), "|", s)
