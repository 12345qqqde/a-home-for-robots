#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== A. 表情 066-139 ==="
timeout 20 aorta service call /display_node/get_supported_emotions '{}' 2>/dev/null | grep -oE '"[0-9]{3}_[A-Za-z_0-9]+"' | sort -u | tail -80

echo "=== B. 关节/腿/IMU 话题 ==="
aorta topic list 2>/dev/null | grep -iE "joint|leg|motor|imu|state|odometry|lowlevel" | head -30

echo "=== C. 当前姿态与运动状态 ==="
timeout 10 curl -s http://127.0.0.1:8766/api/state 2>/dev/null | head -c 600
echo ""
