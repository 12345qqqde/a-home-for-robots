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
   {"name":"task_id","value_json":"\"mv_probe02\""},
   {"name":"base_action_task","value_json":"\"base_action.MOVE_FORWARD\""},
   {"name":"distance_m","value_json":"0.5"},
   {"name":"tts","value_json":"\"confirm\""}]}}
EOF

echo "=== 发送 ==="
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_mv.json /rcp/execute_task 2>&1)
gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
echo "goal=[$gid] len=${#gid}"

echo "=== 等 25s ==="
timeout 35 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 25 /rcp/execute_task 2>&1 | grep -viE "next steps|aorta --group|^\s*$" | head -25
