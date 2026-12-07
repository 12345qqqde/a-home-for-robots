#!/bin/bash
# probe_odom.sh —— 看 IMU 与里程计的字段和频率，判断能否用陀螺仪积分做可靠朝向
source /tmp/dog_env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta

echo "=== /imu_raw 字段 ==="
timeout 10 $A topic echo /imu_raw --count 1 2>/dev/null | head -40
echo "=== /imu_raw 频率 ==="
timeout 6 $A topic hz /imu_raw 2>&1 | grep -E "average rate" | head -3

echo "=== /odometry 字段（含速度） ==="
timeout 10 $A topic echo /odometry --count 1 2>/dev/null | head -40
echo "=== /odometry 频率 ==="
timeout 6 $A topic hz /odometry 2>&1 | grep -E "average rate" | head -3

echo "=== /perception/poses 字段 ==="
timeout 10 $A topic echo /perception/poses --count 1 2>/dev/null | head -30
echo "=== /perception/poses 频率 ==="
timeout 6 $A topic hz /perception/poses 2>&1 | grep -E "average rate" | head -3

echo "=== /slam/status ==="
timeout 10 $A topic echo /slam/status --count 1 2>/dev/null | grep -E "operation_mode|loc_status|odom_status|map_status|num_keyframes|mileage" | head -10
echo "=== DONE ==="
