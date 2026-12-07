#!/bin/bash
source /tmp/dog_env.sh
echo "=== control_enable 原始输出（enable 字段）==="
timeout 15 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | head -14
echo
echo "=== function_input 服务 ==="
timeout 15 aorta service call /function_input '{}' 2>&1 | head -14
echo
echo "=== 状态机当前状态 ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>&1 | grep -E "state_name|current|state_id" | head -10
