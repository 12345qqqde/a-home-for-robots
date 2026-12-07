#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
source install/setup.sh
timeout 14 ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true 2>&1 \
  | grep -E 'block_pose-4\]|depth_enhance-2\]|grasp_planner-11\]|mission_manager-10\]|auth_gate-9\]|supervisor-13\]' \
  | grep -vE 'process started' | head -40
