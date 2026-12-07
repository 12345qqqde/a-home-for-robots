#!/bin/bash
# 站不起来根因：set_run_mode 报 "locomotion control loop is paused" (1003)
# → 需要先恢复控制环。/locomotion/runtime_control 的 command 有 TRY_RESUME_PILOT=1。
source /userdata/vbot/robot_dog/env.sh 2>/dev/null || source /tmp/dog_env.sh 2>/dev/null

echo "=== 0. runtime_control 的请求 schema ==="
timeout 10 aorta service schema /locomotion/runtime_control 2>&1 | head -30
echo
timeout 10 aorta service type /locomotion/runtime_control 2>&1 | head -10

echo
echo "=== 1. runtime_control command=1 (TRY_RESUME_PILOT) ==="
timeout 15 aorta service call /locomotion/runtime_control '{"command":1}' 2>&1 | head -25
sleep 2

echo
echo "=== 2. 再试 set_run_mode ==="
timeout 15 aorta service call /locomotion/set_run_mode \
  '{"mode":0,"target_state":1,"req_id":"st_B","pre_check":false}' 2>&1 | grep -iE 'status|message|error_code' | head -6
sleep 2

echo
echo "=== 3. control_enable 再试（等电机上电完成）==="
for i in 1 2 3; do
  R=$(timeout 12 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | grep -iE 'status:|message:' | head -3)
  echo "  try$i: $R"
  echo "$R" | grep -qi 'SUCCESS' && break
  sleep 3
done

echo
echo "=== 4. 姿态轮询 20s ==="
for i in $(seq 1 10); do
  S=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null)
  P=$(echo "$S" | grep -oP 'posture: *\K[A-Z_]+' | head -1)
  A=$(echo "$S" | grep -oP 'current_action: *"?\K[A-Za-z_]+' | head -1)
  echo "  t+$((i*2))s posture=${P:-?} action=${A:-?}"
  [ "$P" = "STANDING" ] && echo "  >>> 站起来了" && break
  sleep 2
done
