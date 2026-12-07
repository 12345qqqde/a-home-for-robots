#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== aorta 存在? ==="
ls -la $A 2>&1 | head -1
echo "=== service list (locomotion/power) ==="
$A --group default service list 2>&1 | grep -iE 'locomotion|power|run_mode|control' | head -12
echo "=== control_enable 调用(exit code) ==="
$A --group default service call /locomotion/control_enable --json '{"enable":true}' 2>&1
echo "EXIT=$?"
echo "=== set_run_mode 正确字段 ==="
$A --group default service call /locomotion/set_run_mode --json '{"mode":0,"target_state":1,"req_id":"stand1","pre_check":false,"has_is_traction_user_param":true,"is_traction_user_param":false}' 2>&1
echo "EXIT=$?"
sleep 4
echo "=== 姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'action',l.get('current_action'))"
