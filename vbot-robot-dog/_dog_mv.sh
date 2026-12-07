#!/bin/bash
source /tmp/dog_env.sh
cat > /tmp/mv.json <<'JSON'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/move_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"mv_test_2\""},
   {"name":"base_action_task","value_json":"\"base_action.MOVE_FORWARD\""},
   {"name":"distance_m","value_json":"0.3"},
   {"name":"tts","value_json":"\"confirm\""}]}}
JSON
echo "=== 位姿（前）==="
timeout 10 aorta topic echo /odometry --count 1 2>&1 | grep -A4 "pose_position" | head -5
echo "=== 1) send --non-blocking ==="
OUT=$(timeout 15 aorta action send --non-blocking --json @/tmp/mv.json /rcp/execute_task 2>&1)
echo "$OUT" | grep -E "Status|Reply code"
GID=$(echo "$OUT" | grep -oP 'goal-id \K[0-9a-f-]+' | head -1)
GSEC=$(echo "$OUT" | grep -oP 'goal-secret \K[0-9a-f]+' | head -1)
echo "goal-id=$GID"
echo "=== 2) wait 终态 ==="
timeout 45 aorta action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout 35 /rcp/execute_task 2>&1 | grep -iE "^Status|Reply code|Message|terminal" | head -8
echo "=== 运动状态 ==="
timeout 10 aorta topic echo /locomotion/status --count 1 2>&1 | grep -E "posture|motion|current_action"
echo "=== 位姿（后）==="
timeout 10 aorta topic echo /odometry --count 1 2>&1 | grep -A4 "pose_position" | head -5
