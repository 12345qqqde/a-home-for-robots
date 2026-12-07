#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
echo "ROS_DISTRO=$ROS_DISTRO"
echo "=== building robot_vision ==="
colcon build --packages-select robot_vision 2>&1 | tail -40
echo ""
echo "=== exit: $? ==="
