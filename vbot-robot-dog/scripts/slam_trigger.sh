#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null || . /tmp/dog_env.sh
echo "=== slam / sensor 单元状态 ==="
for s in vita_slam.service sensor_normal.target; do
  printf '%s: ' "$s"; systemctl is-active "$s" 2>&1
done
systemctl status vita_slam.service --no-pager 2>&1 | head -8
echo
echo "=== aorta 服务里和 function/system/sensor/slam 有关的 ==="
timeout 20 aorta service list 2>&1 | grep -iE 'function|system|sensor|slam|mode|power' | head -20
echo
echo "=== /rcp/function_input 试探（只读式：空体看报错要什么字段）==="
timeout 15 aorta service call /rcp/function_input '{}' -t 8 2>&1 | head -8
echo
echo "=== /function/following 试探 ==="
timeout 15 aorta service call /function/following '{}' -t 8 2>&1 | head -8