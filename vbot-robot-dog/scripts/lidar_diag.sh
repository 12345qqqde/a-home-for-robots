#!/bin/bash
. /userdata/vbot/robot_dog/env.sh
echo "=== aorta 侧雷达 hz ==="
timeout 14 aorta topic hz /lidar_points 2>&1 | tail -3
echo "=== aorta 侧里程计 hz ==="
timeout 10 aorta topic hz /odometry 2>&1 | tail -2
echo "=== 服务状态 ==="
for s in lidar perception spatial_service; do printf "%s: " "$s"; systemctl is-active $s 2>&1; done
echo "=== ROS2 桥 / zenoh 进程 ==="
ps -eo pid,pcpu,etime,args --sort=-pcpu | grep -iE 'ros2|bridge|zenoh|component_container' | grep -v grep | head -6
echo "=== ROS2 话题 ==="
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
timeout 15 ros2 topic list 2>/dev/null | grep -iE 'lidar|odom|scan|point' | head -10
echo "=== 雷达驱动进程 ==="
ps -eo pid,pcpu,etime,args | grep -iE 'vanjee|lidar' | grep -v grep | head -4