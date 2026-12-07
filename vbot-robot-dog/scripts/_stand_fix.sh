#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 站起(正确位置参数语法) ==="
echo "-- power_saving disable --"
$A service call /system/power_saving/enable '{"enable":false}' 2>&1 | head -c 200; echo
sleep 1
echo "-- control_enable --"
$A service call /locomotion/control_enable '{"enable":true}' 2>&1 | head -c 200; echo
sleep 1
echo "-- set_run_mode MANUAL=0 target_state=1 --"
$A service call /locomotion/set_run_mode '{"mode":0,"target_state":1,"req_id":"stand1","pre_check":false,"has_is_traction_user_param":true,"is_traction_user_param":false}' 2>&1 | head -c 300; echo
sleep 5
echo "=== 姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'action',l.get('current_action'))"
