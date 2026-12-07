#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
send_wait () {
  local rel="$1" to="$2"
  printf '%s' "{\"source\":\"robot_dog\",\"input_type\":\"DagPresetRef\",\"input\":{\"relative_path\":\"$rel\"}}" > /tmp/_g.json
  local OUT=$($A action send --non-blocking --json @/tmp/_g.json /rcp/execute_task 2>&1)
  local GID=$(echo "$OUT" | grep -oE 'goal-id [0-9a-f-]+' | head -1 | cut -d' ' -f2)
  local GSEC=$(echo "$OUT" | grep -oE 'goal-secret [0-9a-f]+' | head -1 | cut -d' ' -f2)
  echo ">>> $rel"
  $A action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout "$to" /rcp/execute_task 2>&1 | grep -iE 'Status:|Message:|error_category_str|task_name|precondition|static|posture' | head -6
}
echo "=== 先坐下 ==="
send_wait "actions/SITUP.json" 30
sleep 1
echo "=== 坐下后姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'action',l.get('current_action'))"
echo "=== 抬左爪 SHAKEHAND_L 完整错误 ==="
send_wait "actions/SHAKEHAND_L.json" 30
