#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178
echo "=== 类型 ==="
for t in /image_left_raw/h265 /image_right_raw/h265 /lidar_points /odometry /locomotion/status /servo/status /imu_raw /vel_cmd /perception/detections2d; do
  printf "%-30s %s\n" "$t" "$(ros2 topic type $t 2>/dev/null | tail -1)"
done
echo "=== 频率 ==="
for t in /image_left_raw/h265 /image_right_raw/h265 /lidar_points /odometry /locomotion/status /servo/status /imu_raw; do
  printf "%-30s " "$t"
  timeout 6 ros2 topic hz $t 2>&1 | grep -o "average rate: [0-9.]*" | tail -1
  echo
done
