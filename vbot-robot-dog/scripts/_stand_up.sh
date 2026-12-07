#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== 当前姿态 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -iE "posture|motion|action" | head -6

echo "=== 尝试站起 FIXED_STAND=1 ==="
timeout 15 aorta service call /locomotion/lowlevel_action \
  '{"mode":1,"pre_check":false,"duration_ms":3000}' 2>&1 | head -12

sleep 4
echo "=== 站起后姿态 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -iE "posture|motion" | head -4
echo "=== 站起后雷达 ==="
timeout 6 aorta topic bw /lidar_points 2>&1 | tail -1
