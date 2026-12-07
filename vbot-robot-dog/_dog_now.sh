#!/bin/bash
source /tmp/dog_env.sh
echo "=== 状态机 ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep -A2 -E "state_id: 2[0-9]" | head -12
echo "=== 运动状态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | tail -8
