#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== servo_status 原始(前1200字符) ==="
timeout 8 $A topic echo /lowlevel/servo_status 2>/dev/null | head -c 1200
echo
echo "=== 长度 ==="
timeout 8 $A topic echo /lowlevel/servo_status 2>/dev/null | wc -c
