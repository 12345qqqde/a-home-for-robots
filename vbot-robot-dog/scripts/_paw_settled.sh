#!/bin/bash
# 等狗站稳(is_robot_static)再握手
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
echo "=== 轮询姿态直到 STANDING（最多20s）==="
for i in $(seq 1 20); do
  P=$(curl -s -m 4 http://127.0.0.1:8766/api/state | python3 -c "import sys,json;print(json.load(sys.stdin).get('locomotion',{}).get('posture',''))" 2>/dev/null)
  echo "t=${i}s posture=$P"
  if [ "$P" = "STANDING" ]; then echo "站稳了"; break; fi
  sleep 1
done
sleep 2
echo "=== 左爪握手 ==="
timeout 30 aorta action send --json @/tmp/_pawL.json /rcp/execute_task 2>&1 | grep -E 'Status:|error_category_str|task_name|"error"' | head -6
sleep 3
echo "=== 右爪握手 ==="
timeout 30 aorta action send --json @/tmp/_pawR.json /rcp/execute_task 2>&1 | grep -E 'Status:|error_category_str|task_name|"error"' | head -6
