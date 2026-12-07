#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null || . /tmp/dog_env.sh
echo "=== 唤醒前 ==="
for s in lidar perception spatial_service vita_slam; do printf '%s: ' "$s"; systemctl is-active "$s"; done
timeout 10 aorta topic echo /system/sm_status --count 1 2>/dev/null | grep -iE 'state|power|mode' | head -6
echo
echo "=== 解除休眠 + 使能 + 站立 ==="
timeout 20 aorta service call /system/power_saving/enable '{}' -t 18 2>&1 | grep -iE 'status|message' | head -3
timeout 20 aorta service call /locomotion/control_enable '{"enable":true}' -t 18 2>&1 | grep -iE 'status|message' | head -3
timeout 20 aorta service call /locomotion/set_run_mode '{"mode":0}' -t 18 2>&1 | grep -iE 'status|message' | head -3
echo "等 20s 看传感器是否随之起来..."
sleep 20
for s in lidar perception spatial_service vita_slam; do printf '%s: ' "$s"; systemctl is-active "$s"; done
echo "--- 姿态 ---"
timeout 12 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -iE 'posture|motion|current_action' | head -4
echo "--- 电池 ---"
timeout 12 aorta topic echo /bms_state --count 1 2>/dev/null | grep -iE 'soc_percent|charger|charge_state' | head -4
echo "--- 雷达 hz ---"
timeout 14 aorta topic hz /lidar_points 2>&1 | tail -2