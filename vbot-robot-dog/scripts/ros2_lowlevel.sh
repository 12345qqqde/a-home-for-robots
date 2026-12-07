#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
for s in /sm/action/lowlevel /head_action; do
  echo "=== $s type ==="; timeout 12 ros2 service type $s 2>&1 | head -3
done
echo "=== lowlevel iface ==="
T=$(timeout 12 ros2 service type /sm/action/lowlevel 2>/dev/null | tail -1)
echo "type=$T"
timeout 12 ros2 interface show "$T" 2>&1 | head -40