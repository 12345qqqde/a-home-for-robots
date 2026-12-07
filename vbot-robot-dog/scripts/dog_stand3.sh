#!/bin/bash
# 站立排查：把每个 service 的完整回包打出来 + 试 lowlevel_action / power_saving 组合
source /userdata/vbot/robot_dog/env.sh 2>/dev/null || source /tmp/dog_env.sh 2>/dev/null

echo "=== A. power_saving 关掉（趴窝省电态是站不起来的前提）==="
timeout 12 aorta service call /system/power_saving/enable '{"type":1,"enable":false}' 2>&1 | head -20
sleep 1

echo
echo "=== B. control_enable（看完整回包）==="
timeout 15 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | head -20
sleep 1

echo
echo "=== C. set_run_mode mode=0 target_state=1（完整回包）==="
timeout 15 aorta service call /locomotion/set_run_mode \
  '{"mode":0,"target_state":1,"req_id":"st_A","pre_check":false}' 2>&1 | head -25
sleep 3

echo
echo "=== D. 试 lowlevel_action 各 mode（哪个是 STAND_UP）==="
for m in 0 1 2 3 4 5; do
  echo "--- lowlevel_action mode=$m"
  timeout 12 aorta service call /sm/action/lowlevel "{\"mode\":$m}" 2>&1 | grep -iE 'status|success|error|message' | head -4
  sleep 2
  P=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -oP 'posture: *\K[A-Z_]+' | head -1)
  A=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -oP 'current_action: *"?\K[A-Za-z_]+' | head -1)
  echo "    -> posture=${P:-?} action=${A:-?}"
  [ "$P" = "STANDING" ] && echo "    >>> mode=$m 站起来了" && break
done

echo
echo "=== E. 最终姿态 ==="
timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -E 'posture|motion|current_action|source'
