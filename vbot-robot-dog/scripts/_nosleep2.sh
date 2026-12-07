#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

call() {
  echo "--- $1  $2"
  timeout 15 aorta service call "$1" "$2" 2>&1 | grep -vE "Calling service|aorta_header|publish_stamp_ns|publisher_node|sequence|Service reply|^\{|^\}" | head -5
}

echo "=== 退出充电省电 type=1 ==="
call /system/power_saving/enable '{"type":1,"enable":false}'
echo "=== 退出姿态省电 type=2 ==="
call /system/power_saving/enable '{"type":2,"enable":false}'
sleep 4

echo "=== 雷达 ==="
timeout 6 aorta topic bw /lidar_points 2>&1 | tail -1
echo "=== 里程计 ==="
timeout 6 aorta topic bw /odometry 2>&1 | tail -1
echo "=== 姿态 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -iE "posture|motion|current_action" | head -4
