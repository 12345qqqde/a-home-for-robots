#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
A=/opt/vita/aorta/bin/aorta

echo "===== A) action_report 25s（谁在发动作）====="
timeout 25 $A topic echo --group 1 /locomotion/action_report 2>&1 \
  | grep -E 'req_id|action_name|terminal_status|source|reason|action_family' | tail -40

echo
echo "===== B) 狗上脚本里有没有主动发 lowlevel/沙下动作 ====="
grep -nE 'lowlevel_action|SAFE_LAYDOWN|action_down|head_touch|FIXED_LAYDOWN|mode.*4' \
  /userdata/vbot/robot_dog/dog_node.py /tmp/dog_voice.py /userdata/vbot/robot_dog/duck_announcer.py 2>/dev/null | head -30

echo
echo "===== C) /system/user_action 或 user 事件话题是否存在 ====="
$A topic list 2>&1 | wc -l
$A topic list 2>&1 | head -60

echo
echo "===== D) sm 相关可调服务 ====="
$A service list 2>&1 | grep -iE 'sm|system|user|touch' | head -20
