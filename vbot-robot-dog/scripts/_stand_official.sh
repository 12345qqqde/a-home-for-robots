#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== SetRunMode.srv ==="
cat /opt/vita/aorta/ros/function_msgs/share/function_msgs/srv/SetRunMode.srv 2>/dev/null | head -40
echo "=== PowerSaving srv ==="
find /opt/vita/aorta/ros -name '*PowerSaving*' 2>/dev/null | head -3
echo "=== 当前 run_mode 状态 ==="
$A --group default topic echo /locomotion/status --count 1 2>/dev/null | head -c 600
echo
echo "=== 站起序列(官方口径) ==="
echo "-- power_saving disable --"
$A --group default service call /system/power_saving/enable --json '{"enable":false}' 2>/dev/null | head -c 200; echo
sleep 1
echo "-- control_enable --"
$A --group default service call /locomotion/control_enable --json '{"enable":true}' 2>/dev/null | head -c 200; echo
sleep 1
echo "-- set_run_mode MANUAL=0 target_state=1 --"
$A --group default service call /locomotion/set_run_mode --json '{"mode":0,"target_state":1,"traction_user_param":{"is_user_param":false}}' 2>/dev/null | head -c 300; echo
sleep 4
echo "=== 站起后姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'action',l.get('current_action'))"
