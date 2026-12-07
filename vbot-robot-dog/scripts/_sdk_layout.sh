#!/bin/bash
echo "=== aorta 目录结构 ==="
ls /opt/vita/aorta/
echo "=== include ==="
ls -la /opt/vita/aorta/include 2>/dev/null || echo "无 include 目录"
echo "=== lib ==="
ls /opt/vita/aorta/lib 2>/dev/null | head -12
echo "=== 有无 Zenoh C 库(可自写订阅) ==="
find / -name "libzenoh*" 2>/dev/null | head -5
echo "=== 有无 ffmpeg(狗上解码用) ==="
which ffmpeg gst-launch-1.0 2>/dev/null
python3 -c "import cv2; print('cv2',cv2.__version__)" 2>&1 | head -2
