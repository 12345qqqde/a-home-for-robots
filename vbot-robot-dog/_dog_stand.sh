#!/bin/bash
source /tmp/dog_env.sh
cat > /tmp/stand.json <<'JSON'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/stand_param.json",
  "template_args":[{"name":"task_id","value_json":"\"stand_up_1\""}]}}
JSON
echo "=== 发起站立 ==="
OUT=$(timeout 15 aorta action send --non-blocking --json @/tmp/stand.json /rcp/execute_task 2>&1)
echo "$OUT" | grep -E "Status|Reply code"
GID=$(echo "$OUT" | grep -oP 'goal-id \K[0-9a-f-]+' | head -1)
GSEC=$(echo "$OUT" | grep -oP 'goal-secret \K[0-9a-f]+' | head -1)
echo "goal-id=$GID"
echo "=== 等终态 ==="
timeout 40 aorta action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout 30 /rcp/execute_task 2>&1 | grep -iE "Status|terminal|error" | head -6
echo "=== 站立后姿态 ==="
timeout 12 aorta topic echo /locomotion/status --count 1 2>&1 | grep -E "posture|motion|current_action"
