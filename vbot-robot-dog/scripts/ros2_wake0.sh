#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== bms charge fields ==="
timeout 12 ros2 topic echo /bms_state --once 2>/dev/null | grep -iE 'charger|charge_state|soc_percent|charging|current' | head -8
echo "=== service types ==="
for s in /system/power_saving/enable /locomotion/control_enable /locomotion/set_run_mode; do
  echo "--- $s"; timeout 10 ros2 service type $s 2>&1 | tail -2
done