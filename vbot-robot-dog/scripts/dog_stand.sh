#!/bin/bash
# 让狗站起来：RCP atom/stand_param.json（实测过的接口，见 _dog_stand.sh）
source /userdata/vbot/robot_dog/env.sh 2>/dev/null || source /tmp/dog_env.sh 2>/dev/null
cat > /tmp/stand.json <<'JSON'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/stand_param.json",
  "template_args":[{"name":"task_id","value_json":"\"stand_up_patrol\""}]}}
JSON
echo "=== 发起站立 ==="
OUT=$(timeout 15 aorta action send --non-blocking --json @/tmp/stand.json /rcp/execute_task 2>&1)
echo "$OUT" | grep -E "Status|Reply code|error" | head -5
GID=$(echo "$OUT" | grep -oP 'goal-id \K[0-9a-f-]+' | head -1)
GSEC=$(echo "$OUT" | grep -oP 'goal-secret \K[0-9a-f]+' | head -1)
echo "goal-id=$GID"
if [ -n "$GID" ]; then
  echo "=== 等终态 ==="
  timeout 40 aorta action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout 30 /rcp/execute_task 2>&1 \
    | grep -iE "Status|terminal|error" | head -6
fi
echo "=== 姿态轮询（最多 30s）==="
for i in $(seq 1 15); do
  P=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -oP 'posture: *\K[A-Z_]+' | head -1)
  A=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -oP 'current_action: *"?\K[A-Za-z_]+' | head -1)
  echo "  t+$((i*2))s posture=${P:-?} action=${A:-?}"
  [ "$P" = "STANDING" ] && break
  sleep 2
done
