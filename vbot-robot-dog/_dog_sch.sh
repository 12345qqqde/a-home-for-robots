#!/bin/bash
source /tmp/dog_env.sh
echo "=== schema 子命令 ==="
aorta schema --help 2>&1 | head -14
echo "=== 找 base_action 相关 schema ==="
aorta schema list 2>&1 | grep -iE "base_action|sit|lie|stand|posture|move" | head -15
echo "=== rcp action info ==="
aorta action info /rcp/execute_task 2>&1 | head -20
