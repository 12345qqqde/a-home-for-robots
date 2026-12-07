#!/bin/bash
# 站不起来的根因：set_run_mode 报 "locomotion control loop is paused" (1003)
# 交接文档第 299 行实测结论：/system/power_saving/enable 的语义是反的，
# 调用（空请求 {}）= 关闭省电。前面试 {"type":1,"enable":false} 报 unknown field: type，
# {"enable":false} 在 _dog_ps.sh 里试过 —— 这里把空请求和 schema 都打出来确认。
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== 0. power_saving/enable 的请求 schema ==="
timeout 10 aorta schema get 'aorta/default/sys/schema_by_key/srv/system/power_saving/enable' 2>&1 | head -40

echo
echo "=== 1. power_saving 空请求 {}（= 关闭省电）==="
timeout 15 aorta service call /system/power_saving/enable '{}' 2>&1 | grep -iE 'status|message|error' | head -6
sleep 3

echo
echo "=== 2. 状态机当前状态 ==="
timeout 8 aorta topic echo -c 1 /system/sm_status 2>&1 | grep -iE 'state_name|state_id|in_power_saving|reason' | head -8

echo
echo "=== 3. control_enable ==="
timeout 15 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | grep -iE 'status|message' | head -4
sleep 2

echo
echo "=== 4. set_run_mode mode=0 target_state=1 ==="
timeout 15 aorta service call /locomotion/set_run_mode \
  '{"mode":0,"target_state":1,"req_id":"st_C","pre_check":false}' 2>&1 | grep -iE 'status|message|error_code' | head -5
sleep 2

echo
echo "=== 5. 姿态轮询 30s ==="
for i in $(seq 1 15); do
  S=$(timeout 6 aorta topic echo /locomotion/status --count 1 2>/dev/null)
  P=$(echo "$S" | grep -oP 'posture: *\K[A-Z_]+' | head -1)
  A=$(echo "$S" | grep -oP 'current_action: *"?\K[A-Za-z_]+' | head -1)
  echo "  t+$((i*2))s posture=${P:-?} action=${A:-?}"
  [ "$P" = "STANDING" ] && echo "  >>> 站起来了" && break
  sleep 2
done
