#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== mode constants ==="
timeout 12 ros2 interface show software_msgs/srv/LowlevelAction 2>&1 | grep -E "^uint8 [A-Z_0-9]+ *=" | head -40
echo "=== precheck RL_TROT ==="
timeout 25 ros2 service call /sm/action/lowlevel software_msgs/srv/LowlevelAction "{target_state: 1, mode: 6, req_id: 'pc1', pre_check: true}" 2>&1 | head -14