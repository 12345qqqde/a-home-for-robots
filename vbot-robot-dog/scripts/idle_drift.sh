#!/bin/bash
# idle_drift.sh —— 狗静止时：IMU 角速度是否为零、里程计位姿是否漂移
source /tmp/dog_env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta

echo "=== 姿态确认 ==="
timeout 10 $A topic echo /locomotion/status --count 1 2>/dev/null | grep -E "posture|motion|current_action"

echo "=== IMU 角速度 x3（间隔 1s，静止应≈0） ==="
for i in 1 2 3; do
  timeout 8 $A topic echo /imu_raw --count 1 2>/dev/null \
    | awk '/angular_velocity:/{f=1} f&&/x:/{print "  ax="$2} f&&/y:/{print "  ay="$2} f&&/z:/{print "  az="$2; f=0}'
  sleep 1
done

echo "=== 里程计位姿 x3（间隔 1s，静止应不变） ==="
for i in 1 2 3; do
  timeout 8 $A topic echo /odometry --count 1 2>/dev/null \
    | awk '/pose_position:/{f=1} f&&/x:/{x=$2} f&&/y:/{y=$2} f&&/z:/{printf "  pos x=%s y=%s\n",x,y; f=0}
           /pose_orientation:/{g=1} g&&/z:/{qz=$2} g&&/w:/{printf "  quat z=%s w=%s\n",qz,$2; g=0}'
  sleep 1
done

echo "=== SLAM 状态 ==="
timeout 10 $A topic echo /slam/status --count 1 2>/dev/null | grep -E "operation_mode|odom_status|map_status|num_keyframes|mileage\b" | head -6
echo "=== DONE ==="
