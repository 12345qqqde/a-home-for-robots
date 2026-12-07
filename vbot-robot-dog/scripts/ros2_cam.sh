#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
timeout 25 ros2 topic list -t 2>/dev/null | grep -iE 'image|camera|stereo|jpeg' | head -12
echo "=== units state ==="
for u in lidar.service perception.service vita_slam.service; do echo "$u: $(systemctl is-active $u)"; done