#!/bin/bash
# 让狗站起来：实测可用序列（dog_voice.py:147-160）
#   /locomotion/control_enable {"enable":true}
#   /locomotion/set_run_mode  {"mode":0,"target_state":1,...}
# 关键：set_run_mode 必须带 target_state=1，否则只设模式不站起。
# 注意 /api/wake（dog_node.py:992）发的是 {"mode":0} —— 缺 target_state，叫不醒。
source /userdata/vbot/robot_dog/env.sh 2>/dev/null || source /tmp/dog_env.sh 2>/dev/null

call() {
  local svc="$1" payload="$2"
  echo "--- $svc  $payload"
  timeout 12 aorta service call "$svc" "$payload" 2>&1 | grep -vE '^\s*$' | head -8
  sleep 1.0
}

echo "=== 1. control_enable ==="
call /locomotion/control_enable '{"enable":true}'

echo "=== 2. set_run_mode mode=0 target_state=1 ==="
call /locomotion/set_run_mode '{"mode":0,"target_state":1,"req_id":"stand_patrol_1","pre_check":false}'

echo "=== 3. 姿态轮询（最多 40s）==="
for i in $(seq 1 20); do
  S=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null)
  P=$(echo "$S" | grep -oP 'posture: *\K[A-Z_]+' | head -1)
  A=$(echo "$S" | grep -oP 'current_action: *"?\K[A-Za-z_]+' | head -1)
  M=$(echo "$S" | grep -oP 'motion: *\K[A-Z_]+' | head -1)
  echo "  t+$((i*2))s posture=${P:-?} motion=${M:-?} action=${A:-?}"
  [ "$P" = "STANDING" ] && echo "  >>> 站起来了" && break
  sleep 2
done
