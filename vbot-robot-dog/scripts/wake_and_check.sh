#!/bin/bash
# wake_and_check.sh —— 解除休眠 → 使能 → 站立，并回报雷达/位姿是否可用
source /tmp/dog_env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta

echo "=== BEFORE ==="
timeout 12 $A topic echo /bms_state --count 1 2>/dev/null | head -20
echo "--- loco ---"
timeout 12 $A topic echo /locomotion/status --count 1 2>/dev/null | head -12

echo "=== WAKE 1: power_saving {} ==="
timeout 15 $A service call /system/power_saving/enable '{}' -t 8 2>&1 | tail -5
echo "=== WAKE 2: control_enable ==="
timeout 15 $A service call /locomotion/control_enable '{"enable":true}' -t 8 2>&1 | tail -5
echo "=== WAKE 3: set_run_mode 0 ==="
timeout 15 $A service call /locomotion/set_run_mode '{"mode":0}' -t 8 2>&1 | tail -5

sleep 3
echo "=== AFTER loco ==="
timeout 12 $A topic echo /locomotion/status --count 1 2>/dev/null | head -12
echo "=== AFTER bms ==="
timeout 12 $A topic echo /bms_state --count 1 2>/dev/null | grep -E "soc_percent|is_charger|charge_state" | head -5

echo "=== LIDAR hz (5s) ==="
timeout 8 $A topic hz /lidar_points 2>&1 | head -6
echo "=== ODOM ==="
timeout 12 $A topic echo /odometry --count 1 2>/dev/null | head -14
echo "=== SERVICES ==="
systemctl is-active lidar.service perception.service spatial_service.service 2>&1 | head -5
echo "=== DONE ==="
