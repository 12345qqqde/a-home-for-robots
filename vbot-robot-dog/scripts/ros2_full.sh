#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== all topics (names+types) ==="
timeout 25 ros2 topic list -t 2>/dev/null | grep -iE 'lidar|odom|bms|grid|pose|detect|vel|scan' | head -14
echo "=== all services ==="
timeout 25 ros2 service list 2>/dev/null | grep -iE 'lowlevel|rcp|action|execute|joy|vel|slam' | head -12