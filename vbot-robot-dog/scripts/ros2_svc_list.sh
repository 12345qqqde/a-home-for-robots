#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== slam services on ros2 ==="
timeout 20 ros2 service list 2>/dev/null | grep -iE 'slam|map|power|control_enable|run_mode' | head -10
echo "=== types ==="
for s in /slam/set_slam_mode /slam/query_map; do echo "--- $s"; timeout 10 ros2 service type $s 2>&1 | head -2; done