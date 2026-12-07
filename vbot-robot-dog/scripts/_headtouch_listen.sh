#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 监听 /uwb/head_touch 25秒（请在这期间摸狗头）==="
timeout 25 $A topic echo /uwb/head_touch 2>/dev/null | grep -iE 'total_count|since_boot_count' | head -40
echo "=== 监听结束 ==="
