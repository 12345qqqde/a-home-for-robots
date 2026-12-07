#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
TID="turn_$(date +%s%3N)"
cat > /tmp/_turn_goal.json <<EOF
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"atom/rotate_param.json","template_args":[{"name":"task_id","value_json":"\"$TID\""},{"name":"angle_rad","value_json":"0.3"},{"name":"tts","value_json":"\"confirm\""}]}}
EOF
echo "=== 发 turn 0.3rad (正确 template_args 格式) ==="
curl -s -m 20 -X POST http://127.0.0.1:8766/api/action -H 'Content-Type: application/json' -d "{\"goal\":$(cat /tmp/_turn_goal.json),\"timeout\":15}" | python3 -c "import sys,json; d=json.load(sys.stdin); print('ok',d.get('ok'),'status',d.get('status')); w=d.get('wait',''); import re; m=re.search(r'error_category_name\"?:\"?(\w+)',w); print('err_cat',m.group(1) if m else 'none'); m2=re.search(r'\"message\":\"([^\"]{0,80})',w); print('msg',m2.group(1) if m2 else w[-120:])"
echo "=== 姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'))"
