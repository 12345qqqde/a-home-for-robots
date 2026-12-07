#!/bin/bash
source /tmp/dog_env.sh
echo "=== aorta action 子命令 ==="
aorta action --help 2>&1 | head -20
echo "=== 尝试列出可用动作 ==="
aorta action list 2>&1 | head -25
