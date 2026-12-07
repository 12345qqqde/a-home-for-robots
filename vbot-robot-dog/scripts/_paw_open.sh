#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
send_wait () {
  local rel="$1" to="$2" args="$3"
  if [ -n "$args" ]; then
    printf '%s' "{\"source\":\"robot_dog\",\"input_type\":\"DagPresetRef\",\"input\":{\"relative_path\":\"$rel\",\"template_args\":$args}}" > /tmp/_g.json
  else
    printf '%s' "{\"source\":\"robot_dog\",\"input_type\":\"DagPresetRef\",\"input\":{\"relative_path\":\"$rel\"}}" > /tmp/_g.json
  fi
  local OUT=$($A action send --non-blocking --json @/tmp/_g.json /rcp/execute_task 2>&1)
  local GID=$(echo "$OUT" | grep -oE 'goal-id [0-9a-f-]+' | head -1 | cut -d' ' -f2)
  local GSEC=$(echo "$OUT" | grep -oE 'goal-secret [0-9a-f]+' | head -1 | cut -d' ' -f2)
  $A action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout "$to" /rcp/execute_task 2>&1 | grep -iE 'Observed terminal|nearest clearance|obstacle points|error_category_str' | head -3
}
echo "=== A. 原地直接抬左爪 ==="
send_wait "actions/SHAKEHAND_L.json" 25
echo "=== B. 前进0.6m到开阔处 ==="
TID="mv_$(date +%s%3N)"
send_wait "atom/move_param.json" 15 "[{\"name\":\"task_id\",\"value_json\":\"\\\"$TID\\\"\"},{\"name\":\"base_action_task\",\"value_json\":\"\\\"base_action.forward\\\"\"},{\"name\":\"distance_m\",\"value_json\":\"0.6\"},{\"name\":\"tts\",\"value_json\":\"\\\"confirm\\\"\"}]"
sleep 1
echo "=== C. 开阔处再抬左爪 ==="
send_wait "actions/SHAKEHAND_L.json" 25
echo "=== 姿态/充电 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; b=d.get('bms') or {}; print('posture',l.get('posture'),'charging',b.get('charging'),'cur',b.get('current_ma'))"
