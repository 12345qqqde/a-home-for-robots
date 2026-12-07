#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
echo "=== publishers ==="
for t in /lidar_points /odometry /perception/detections2d /grid_map/compressed /bms_state; do
  echo "--- $t"; timeout 12 ros2 topic info $t -v 2>/dev/null | grep -E 'Publisher count|Reliability' | head -3
done
echo "=== processes ==="
pgrep -af 'vanjee|slam_node|yolo_detector|stereo' | head -8
echo "=== hz lidar 6s ==="
timeout 8 ros2 topic hz /lidar_points 2>&1 | tail -2