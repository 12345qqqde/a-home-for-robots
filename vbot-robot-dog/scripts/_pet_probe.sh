#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 活跃话题全表(前60) ==="
$A topic list 2>&1 | head -60
echo "=== IMU 一帧 ==="
timeout 5 $A topic echo /imu_raw --count 1 2>/dev/null | head -c 500
echo
echo "=== 头伺服实际角(摸头会偏离指令) ==="
timeout 5 $A topic echo /lowlevel/servo_status --count 1 2>/dev/null | head -c 500
