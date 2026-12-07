#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== lowlevel iface full ==="
timeout 12 ros2 interface show software_msgs/srv/LowlevelAction 2>&1 | sed -n '40,130p'
echo "=== bms ==="
timeout 12 ros2 topic echo /bms_state --once 2>/dev/null | grep -iE 'soc|charge|voltage' | head -6
echo "=== odom ==="
timeout 12 ros2 topic echo /odometry --once 2>/dev/null | grep -A4 'pose:' | head -10