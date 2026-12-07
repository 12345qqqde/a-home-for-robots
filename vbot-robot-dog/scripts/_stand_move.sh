#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

c() { timeout 20 aorta service call "$1" "$2" 2>&1 | grep -E "status:|message:|error_code:" | tr '\n' ' '; echo; }
sm() { timeout 8 aorta topic echo -c 1 /system/sm_status 2>&1 | grep -m1 "state_name"; }
pos() { timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|current_action:" | tr '\n' ' '; echo; }
odom() { timeout 8 aorta topic echo -c 1 /odometry 2>&1 | grep -A4 "pose:" | grep -E "x:|y:" | tr '\n' ' '; echo; }

echo "=== 站前三步 ==="
echo "1 power_saving {} : $(c /system/power_saving/enable '{}')"
sleep 2
echo "2 control_enable  : $(c /locomotion/control_enable '{"enable":true}')"
sleep 2
echo "3 set_run_mode 0  : $(c /locomotion/set_run_mode '{"mode":0}')"
for i in 1 2 3 4 5 6 7 8; do sleep 2; p=$(pos); echo "  +$((i*2))s $p"; case "$p" in *STANDING*) break;; esac; done

echo "=== 站位 odom ==="
odom

echo "=== 前进 0.5m ==="
cat > /tmp/_mv.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/move_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"mv_go01\""},
   {"name":"base_action_task","value_json":"\"base_action.MOVE_FORWARD\""},
   {"name":"distance_m","value_json":"0.5"},
   {"name":"tts","value_json":"\"confirm\""}]}}
EOF
out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_mv.json /rcp/execute_task 2>&1)
gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
timeout 35 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 25 /rcp/execute_task 2>&1 \
  | grep -E "Status:|Message:|error_category_str" | head -5
echo "=== 之后 odom ==="
odom
echo "=== 姿态 ==="
pos
