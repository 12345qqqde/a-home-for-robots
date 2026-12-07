#!/bin/bash
source /tmp/dog_env.sh
echo "=== ls edu ==="; ls -l /opt/vita/aorta/edu/ 2>&1 | head -5
echo "=== topic list head ==="; timeout 12 aorta topic list 2>&1 | head -6
echo "=== raw service call ==="
timeout 25 aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | head -25