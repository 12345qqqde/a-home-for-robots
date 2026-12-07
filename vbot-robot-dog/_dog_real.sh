#!/bin/bash
source /tmp/dog_env.sh
echo "=== 图像服务 schema ==="
timeout 15 aorta service call /get_jpeg_images --help 2>&1 | head -20
echo "=== 雷达点云（1 条）==="
timeout 20 aorta topic echo /lidar_points --count 1 2>&1 | head -25
