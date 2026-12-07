#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
echo "=== 服务列表 ==="
timeout 20 ros2 service list 2>&1 | head -30
echo "=== 状态机状态 /sm/status ==="
timeout 10 ros2 topic echo /sm/status --once 2>&1 | head -15
echo "=== 桥接节点参数 ==="
timeout 15 ros2 param list /aorta_ros2_bridge 2>&1 | head -20
