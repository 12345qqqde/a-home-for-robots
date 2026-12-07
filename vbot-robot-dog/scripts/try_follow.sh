#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null || . /tmp/dog_env.sh
echo "=== function_input 空体完整回复 ==="
timeout 15 aorta service call /rcp/function_input '{}' -t 8 2>&1 | sed -n '1,40p'
echo
echo "=== following 空体完整回复 ==="
timeout 15 aorta service call /function/following '{}' -t 8 2>&1 | sed -n '1,40p'
echo
echo "=== 试 following mode=1 (FOLLOWING)，看是否拉起传感器 ==="
timeout 20 aorta service call /function/following '{"mode":1}' -t 12 2>&1 | sed -n '1,30p'
sleep 10
for s in lidar perception spatial_service vita_slam; do
  printf '%s: ' "$s"; systemctl is-active "$s" 2>&1
done
echo "--- 雷达 hz ---"
timeout 12 aorta topic hz /lidar_points 2>&1 | tail -2