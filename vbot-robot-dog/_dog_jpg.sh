#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
echo "=== 服务类型 ==="
for s in /get_jpeg_images /slam/query_map /locomotion/runtime_control /function/following; do
  printf "%-32s %s\n" "$s" "$(ros2 service type $s 2>/dev/null | tail -1)"
done
echo "=== get_jpeg_images 接口定义 ==="
ros2 interface show $(ros2 service type /get_jpeg_images 2>/dev/null | tail -1) 2>&1 | head -30
