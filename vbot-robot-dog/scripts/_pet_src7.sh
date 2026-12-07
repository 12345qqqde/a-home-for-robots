#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
A=/opt/vita/aorta/bin/aorta

echo "===== 1) 谁在给狗发动作：抓 40s 内所有 lowlevel/body/head 请求 ====="
echo "--- body_action_status ---"
timeout 12 $A topic echo /locomotion/body_action_status 2>&1 | head -25
echo "--- head_status ---"
timeout 8 $A topic echo /lowlevel/servo_status --count 1 2>&1 | grep -E 'name|target|current' | head -20

echo
echo "===== 2) dog_node 的 HTTP 有没有被外部调用（看 access 日志/最近请求）====="
ls -la /userdata/vbot/robot_dog/*.log 2>/dev/null
tail -5 /userdata/vbot/robot_dog/node.log

echo
echo "===== 3) 有没有东西在往 8767(dog_voice) 发请求 ====="
ss -tnp 2>/dev/null | grep -E ':8767|:8768|:9110' | head -20

echo
echo "===== 4) 当前是否有 curl/python 在调狗的服务（看进程）====="
ps aux 2>/dev/null | grep -E 'curl|aorta service' | grep -v grep | head -15
