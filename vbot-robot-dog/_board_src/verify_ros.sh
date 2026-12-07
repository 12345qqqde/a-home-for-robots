#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
source install/setup.sh
echo "=== 1. 自定义消息 ==="
ros2 interface list 2>/dev/null | grep -i robot_vision
echo ""
echo "=== 2. Block 消息定义 ==="
ros2 interface show robot_vision_interfaces/msg/Block 2>&1 | head -14
echo ""
echo "=== 3. 包是否可见 ==="
ros2 pkg list 2>/dev/null | grep robot_vision
echo ""
echo "=== 4. 启动 launch（仿真 dry-run，10秒） ==="
timeout 10 ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true 2>&1 | head -50
