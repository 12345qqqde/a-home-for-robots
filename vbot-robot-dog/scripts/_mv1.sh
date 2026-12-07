#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

cat > /tmp/_mv.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/move_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"mv_probe01\""},
   {"name":"base_action_task","value_json":"\"base_action.MOVE_FORWARD\""},
   {"name":"distance_m","value_json":"0.5"},
   {"name":"tts","value_json":"\"confirm\""}]}}
EOF

echo "=== 发送 ==="
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_mv.json /rcp/execute_task 2>&1)
echo "$out" | head -20
gid=$(echo "$out" | grep -oE '\-\-goal-id [0-9a-fA-F-]+' | awk '{print $2}')
gsec=$(echo "$out" | grep -oE '\-\-goal-secret [0-9a-f]+' | awk '{print $2}')
echo "goal=$gid"

echo "=== 等 25s ==="
timeout 35 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 25 /rcp/execute_task 2>&1 | grep -vE "^\s*$" | head -30

echo "=== 动作报表 ==="
timeout 8 aorta topic echo -c 3 /locomotion/action_report 2>&1 | grep -iE "status|code|reason|message|action_id" | head -20
echo "=== body task report ==="
timeout 8 aorta topic echo -c 3 /locomotion/body/task_report 2>&1 | grep -iE "status|code|reason|message|task" | head -20
