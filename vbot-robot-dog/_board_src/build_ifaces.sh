#!/bin/bash
set -e
cd /root/ws
source /opt/ros/jazzy/setup.bash
echo "ROS_DISTRO=$ROS_DISTRO"
echo "=== building robot_vision_interfaces ==="
colcon build --packages-select robot_vision_interfaces 2>&1 | tail -30
