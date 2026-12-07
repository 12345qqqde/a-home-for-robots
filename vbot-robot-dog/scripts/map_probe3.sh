#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== info -v ==="
timeout 10 ros2 topic info /grid_map/compressed -v 2>&1 | head -25
echo "=== hz ==="
timeout 6 ros2 topic hz /grid_map/compressed 2>&1 | head -3
echo "=== echo head ==="
timeout 10 ros2 topic echo /grid_map/compressed --once 2>&1 | head -c 700 | cat -v