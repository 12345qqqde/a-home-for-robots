#!/bin/bash
# 查 SLAM / 雷达节点状态与服务
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== 节点列表 ==="
timeout 8 aorta node list 2>&1 | head -30
echo "=== 服务 slam 相关 ==="
timeout 8 aorta service list 2>&1 | grep -i slam
echo "=== query_map ==="
timeout 8 aorta service call /slam/query_map '{}' 2>&1 | head -30
echo "=== set_slam_mode ==="
timeout 8 aorta service call /slam/set_slam_mode '{}' 2>&1 | head -20
echo "=== 进程 ==="
ps aux | grep -iE "slam|lidar|livox|fast_lio|lio" | grep -v grep | head -10
