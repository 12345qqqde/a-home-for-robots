#!/bin/bash
source /tmp/dog_env.sh
echo "=== control_enable {enable:true} ==="
timeout 20 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | tail -12
sleep 5
echo "=== 运动状态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | tail -8
echo "=== 状态机 ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep "state_name" | tail -2
