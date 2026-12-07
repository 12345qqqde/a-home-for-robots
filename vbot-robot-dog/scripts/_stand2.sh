#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== LowlevelAction 真实字段 ==="
timeout 8 aorta service info /locomotion/lowlevel_action 2>&1 | head -40
echo
echo "=== 只给 mode=1 (FIXED_STAND) ==="
timeout 20 aorta service call /locomotion/lowlevel_action '{"mode":1}' 2>&1 | head -14
sleep 5
echo "=== 姿态 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -iE "posture|motion|current_action" | head -4
echo "=== 雷达 ==="
timeout 6 aorta topic bw /lidar_points 2>&1 | tail -1
