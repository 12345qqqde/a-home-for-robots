#!/bin/bash
source /tmp/dog_env.sh
echo "=== 主题 ==="
timeout 25 aorta topic list 2>&1 | head -25
echo "=== 里程计 ==="
timeout 15 aorta topic echo /odometry --count 1 2>&1 | head -20
