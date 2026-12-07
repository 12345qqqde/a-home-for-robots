#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== nodes ==="
timeout 8 aorta nodes 2>&1 | head -40
echo "=== service list (all) ==="
timeout 8 aorta service list 2>&1 | head -40
echo "=== topic list count ==="
timeout 8 aorta topic list 2>&1 | wc -l
echo "=== 关键进程 ==="
ps aux | grep -E "slam|lidar|point_lio|lio|nav" | grep -v grep | awk '{print $2, $11, $12, $13}' | head -10
echo "=== 最近日志 ==="
ls -lt /opt/vita/aorta/log 2>/dev/null | head -8
