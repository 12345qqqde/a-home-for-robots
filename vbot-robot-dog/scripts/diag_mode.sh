#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== mode-ish topics ==="
timeout 15 aorta topic list 2>/dev/null | grep -iE 'mode|act|system|state|config' | head -12
echo "=== services ==="
timeout 15 aorta service list 2>/dev/null | grep -iE 'mode|act|system|start' | head -12
echo "=== sudo probe ==="
echo 'vbot' | sudo -S -p '' systemctl is-active lidar.service 2>&1 | tail -2