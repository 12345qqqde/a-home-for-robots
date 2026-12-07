#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
source install/setup.sh
timeout 12 ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true 2>&1 \
  | grep -A30 'block_detector-3\] Traceback' | head -40
