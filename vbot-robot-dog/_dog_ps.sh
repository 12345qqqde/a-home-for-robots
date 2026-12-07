#!/bin/bash
source /tmp/dog_env.sh
echo "=== 关闭省电 enable=false ==="
timeout 15 aorta service call /system/power_saving/enable '{"enable":false}' 2>&1 | tail -12
sleep 4
echo "=== 状态机 ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep -B1 -A1 "active_state" | head -8
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep "state_name" | tail -3
echo "=== 运动状态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | tail -7
