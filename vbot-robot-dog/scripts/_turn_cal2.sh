#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== 姿态 ==="
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|motion:|current_action:"
echo "=== odometry 原文 ==="
timeout 8 aorta topic echo -c 1 /odometry 2>&1 | head -30

echo "=== 站起三步 ==="
timeout 20 aorta service call /system/power_saving/enable '{}' 2>&1 | grep -E "status:|message:" | tr '\n' ' '; echo
sleep 2
timeout 20 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | grep -E "status:|message:" | tr '\n' ' '; echo
sleep 2
timeout 20 aorta service call /locomotion/set_run_mode '{"mode":0}' 2>&1 | grep -E "status:|message:" | tr '\n' ' '; echo
sleep 5
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|current_action:"

echo "=== 转 0.5 left，带失败原因 ==="
cat > /tmp/_rt.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/rotate_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"rt_cal1\""},
   {"name":"angle_rad","value_json":"0.5"},
   {"name":"tts","value_json":"\"confirm\""}]}}
EOF
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_rt.json /rcp/execute_task 2>&1)
gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
timeout 40 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 30 /rcp/execute_task 2>&1 \
  | grep -E "Status:|Message:" | head -3
