#!/bin/bash
source /tmp/dog_env.sh
sleep 6
echo "=== 状态机 ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep "state_name" | tail -3
echo "=== 运动状态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | tail -8
