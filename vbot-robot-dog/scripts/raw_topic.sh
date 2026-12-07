#!/bin/bash
source /tmp/dog_env.sh
echo "=== echo lidar raw ==="
timeout 15 aorta topic echo /lidar_points --count 1 2>&1 | head -8
echo "=== echo bms raw ==="
timeout 12 aorta topic echo /bms_state --count 1 2>&1 | head -6
echo "=== schema list ==="
timeout 10 aorta schema list 2>&1 | head -5
echo "=== aorta subcommands ==="
aorta --help 2>&1 | head -20