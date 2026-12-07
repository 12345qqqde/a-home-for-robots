#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

show() {
  echo "--- $1  $2"
  timeout 20 aorta service call "$1" "$2" 2>&1 | grep -vE "Calling service|aorta_header|publish_stamp_ns|publisher_node|sequence|Service reply|^\{|^\}" | head -6
}

echo "=== 1) 关省电 {} ==="
show /system/power_saving/enable '{}'
sleep 3
echo "=== 2) 使能控制 ==="
show /locomotion/control_enable '{"enable":true}'
sleep 2
echo "=== 3) 站起 mode=0 ==="
show /locomotion/set_run_mode '{"mode":0}'
sleep 7

echo "=== 姿态 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -iE "posture|motion|current_action" | head -4
echo "=== 雷达 ==="
timeout 6 aorta topic bw /lidar_points 2>&1 | tail -1
echo "=== 里程计 ==="
timeout 6 aorta topic bw /odometry 2>&1 | tail -1
