#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 全部话题(找 touch/uwb/head/imu) ==="
$A topic list 2>/dev/null | grep -iE 'touch|uwb|head|imu|body' | head -20
echo "=== 全部服务(找 touch/uwb/head) ==="
$A service list 2>/dev/null | grep -iE 'touch|uwb|head|firmware' | head -15
echo "=== UWB 固件版本 ==="
$A service call /firmware_version/uwb '{}' 2>&1 | head -c 250
echo
echo "=== head_status 话题(摸头可能引起头伺服变化) ==="
timeout 5 $A topic echo /locomotion/head_status --count 1 2>/dev/null | head -c 400
