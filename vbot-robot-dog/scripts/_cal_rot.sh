#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

pose() {
  timeout 8 aorta topic echo -c 1 /odometry 2>&1 > /tmp/_od.txt
  awk '
    /x:/ {if(!xs){x=$2; xs=1} }
    /y:/ {if(!ys){y=$2; ys=1} }
    /z:/ {if(qz==""){qz=$2} }
    /w:/ {if(qw==""){qw=$2} }
    END{
      yaw = 2*atan2(qz, qw);
      printf "x=%.3f y=%.3f yaw=%.3f\n", x, y, yaw;
    }' /tmp/_od.txt
}

stand() {
  timeout 20 aorta service call /system/power_saving/enable '{}' >/dev/null 2>&1
  sleep 1
  timeout 20 aorta service call /locomotion/control_enable '{"enable":true}' >/dev/null 2>&1
  sleep 1
  timeout 20 aorta service call /locomotion/set_run_mode '{"mode":0}' >/dev/null 2>&1
  sleep 4
}

send_preset() {
  local path="$1"; shift
  cat > /tmp/_tp.json
  local out=$(timeout 20 aorta action send --non-blocking --json @/tmp/_tp.json /rcp/execute_task 2>&1)
  local gid=$(echo "$out" | grep -m1 -oE 'Goal ID: [0-9a-fA-F-]+' | awk '{print $3}' | tr -d '\r\n')
  local gsec=$(echo "$out" | grep -m1 -oE 'Goal Secret: [0-9a-f]+' | awk '{print $3}' | tr -d '\r\n')
  timeout 40 aorta action wait --goal-id "$gid" --goal-secret "$gsec" --timeout 30 /rcp/execute_task 2>&1 \
    | grep -E "^\s+Status:|^Status:" | head -1 | tr -d ' '
}

rot() {  # $1 = angle_rad
cat > /tmp/_tp.json <<EOF
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/rotate_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"rt_cal\""},
   {"name":"angle_rad","value_json":"$1"},
   {"name":"tts","value_json":"\"none\""}]}}
EOF
send_preset atom/rotate_param.json
}

mov() {  # $1 = distance
cat > /tmp/_tp.json <<EOF
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"atom/move_param.json",
  "template_args":[
   {"name":"task_id","value_json":"\"mv_cal\""},
   {"name":"base_action_task","value_json":"\"base_action.MOVE_FORWARD\""},
   {"name":"distance_m","value_json":"$1"},
   {"name":"tts","value_json":"\"none\""}]}}
EOF
send_preset atom/move_param.json
}

echo "== 站起 =="; stand
echo "P0 $(pose)"

echo "== rot +0.5 =="; rot 0.5; sleep 1
echo "P1 $(pose)"

echo "== rot +0.5 =="; rot 0.5; sleep 1
echo "P2 $(pose)"

echo "== rot -0.5 =="; rot -0.5; sleep 1
echo "P3 $(pose)"

echo "== mov 0.5 =="; mov 0.5; sleep 1
echo "P4 $(pose)"

echo "== 姿态 =="
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:"
