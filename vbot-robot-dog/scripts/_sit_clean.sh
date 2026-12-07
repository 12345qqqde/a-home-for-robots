#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 当前 locomotion 状态 ==="
$A topic echo /locomotion/status --count 1 2>/dev/null | grep -iE 'posture|motion|current_action|source' | head -5
echo "=== 发 SITUP，等 35s 抓完整终态 ==="
printf '%s' '{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SITUP.json"}}' > /tmp/_sit.json
OUT=$($A action send --non-blocking --json @/tmp/_sit.json /rcp/execute_task 2>&1)
echo "$OUT" | grep -iE 'goal-id|error|busy|reject' | head -3
GID=$(echo "$OUT" | grep -oE 'goal-id [0-9a-f-]+' | head -1 | cut -d' ' -f2)
GSEC=$(echo "$OUT" | grep -oE 'goal-secret [0-9a-f]+' | head -1 | cut -d' ' -f2)
$A action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout 35 /rcp/execute_task 2>&1 | grep -iE 'Status|Message|error_category|task_name|charger|posture|static|precondition' | head -10
echo "=== 终态姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'action',l.get('current_action'))"
