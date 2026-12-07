#!/bin/bash
cd /root/ob_src
source /opt/ros/jazzy/setup.bash
echo "=== workspace layout ==="
mkdir -p /root/ob_ws/src
rm -rf /root/ob_ws/src/OrbbecSDK_ROS2
cp -r /root/ob_src/OrbbecSDK_ROS2 /root/ob_ws/src/
cd /root/ob_ws
echo "=== building orbbec_camera_msgs ==="
colcon build --packages-select orbbec_camera_msgs 2>&1 | tail -15
echo ""
echo "=== building orbbec_camera ==="
colcon build --packages-select orbbec_camera --cmake-args -DCMAKE_BUILD_TYPE=Release 2>&1 | tail -30
