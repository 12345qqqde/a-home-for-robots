#!/bin/bash
echo "=== /opt/vita/aorta/ros 结构 ==="
ls /opt/vita/aorta/ros/ 2>&1 | head -20
echo "=== camera_msgs 里有什么 ==="
ls /opt/vita/aorta/ros/camera_msgs/ 2>&1 | head
ls /opt/vita/aorta/ros/camera_msgs/srv/ 2>&1 | head -5
echo "=== GetJpegImages.srv 内容 ==="
cat /opt/vita/aorta/ros/camera_msgs/srv/GetJpegImages.srv 2>&1 | head -30
echo "=== 找 setup.bash ==="
find /opt/vita/aorta -maxdepth 3 -name "setup.bash" 2>/dev/null | head -5
