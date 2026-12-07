#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
source /opt/vita/aorta/ros/local_setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178
ros2 daemon stop >/dev/null 2>&1
sleep 2
echo "=== 调服务（60 秒超时）==="
timeout 60 ros2 service call /get_jpeg_images camera_msgs/srv/GetJpegImages "{request: [{channel_id: 0, width: 640, height: 480, quality: 80, undistort: false}]}" > /tmp/jpg_call.log 2>&1
echo "exit=$?"
echo "--- 输出前 30 行 ---"
head -30 /tmp/jpg_call.log
echo "--- 大小 ---"
wc -c /tmp/jpg_call.log
