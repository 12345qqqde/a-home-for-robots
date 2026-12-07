#!/bin/bash
source /tmp/dog_env.sh
echo "=== 最近的动作目标终态 ==="
aorta action goals 2>&1 | tail -30
