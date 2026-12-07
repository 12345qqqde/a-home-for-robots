#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
echo "=== rebuild ==="
colcon build --packages-select robot_vision_interfaces robot_vision 2>&1 | tail -8
source install/setup.sh
echo ""
echo "=== launch (sim + dry_run, 12s) ==="
timeout 12 ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true 2>&1 | head -60
