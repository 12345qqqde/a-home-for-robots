#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

get_yaw() {
  timeout 8 aorta topic echo -c 1 /odometry 2>&1 | tr -d '\n' | \
    grep -oE 'yaw[-: ]+[-0-9.]+' | head -1
}

run_preset() {
  local rel="$1" tid="$2"
  cat > /tmp/_r.json <<EOF
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"$rel"}}
EOF
  local out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_r.json /rcp/execute_task 2>&1)
  local gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
  local gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
  timeout 35 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 25 /rcp/execute_task 2>&1 \
    | grep -E "^Status:|Status: " | head -1
}

echo "=== 转前 yaw ==="; get_yaw
echo "=== turn_left 0.5rad ==="
cat > /tmp/_rt.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/rotate_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"rt_probe\""},
   {"name":"angle_rad","value_json":"0.5"},
   {"name":"tts","value_json":"\"confirm\""}]}}
EOF
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_rt.json /rcp/execute_task 2>&1)
gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
timeout 40 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 30 /rcp/execute_task 2>&1 \
  | grep -E "Status:" | head -1
sleep 1
echo "=== 转后 yaw ==="; get_yaw
echo "=== 再 turn_left 0.5rad 一次 ==="
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_rt.json /rcp/execute_task 2>&1)
gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
timeout 40 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 30 /rcp/execute_task 2>&1 \
  | grep -E "Status:" | head -1
sleep 1
echo "=== 最终 yaw ==="; get_yaw
