#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== h265 话题是否存在 + 频率 ==="
timeout 10 $A topic hz /image_left_raw/h265 2>&1 | head -6
echo "=== h265 消息大小(前2KB) ==="
timeout 6 $A topic echo /image_left_raw/h265 2>/dev/null | head -30
echo "=== 其他图像话题频率 ==="
for t in /image_left_raw/h265_half /image_left_raw/h265_quarter; do
  echo "-- $t --"; timeout 6 $A topic hz $t 2>&1 | head -3
done
echo "=== 本机解码能力 ==="
python3 -c "import cv2; print('cv2', cv2.__version__)" 2>&1 | head -2
which ffmpeg 2>/dev/null || echo "no ffmpeg"
