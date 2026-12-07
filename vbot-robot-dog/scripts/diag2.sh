#!/bin/bash
echo "=== process count ==="; ps -e --no-headers 2>/dev/null | wc -l
echo "=== threads total ==="; ps -eL --no-headers 2>/dev/null | wc -l
echo "=== top process names ==="; ps -eo comm= 2>/dev/null | sort | uniq -c | sort -rn | head -12
echo "=== aorta/python procs ==="; pgrep -af 'aorta|python3 /tmp' 2>/dev/null | head -15
echo "=== raw service call ==="
source /tmp/dog_env.sh 2>/dev/null
timeout 25 aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | head -12