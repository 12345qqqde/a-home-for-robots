#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
source /opt/vita/aorta/ros/local_setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178
echo "=== 服务是否在列表里（同一环境）==="
ros2 service list 2>&1 | grep -c jpeg
ros2 service type /get_jpeg_images 2>&1 | tail -1
echo "=== CLI 调用（空请求）==="
timeout 25 ros2 service call /get_jpeg_images camera_msgs/srv/GetJpegImages "{}" 2>&1 | head -25
