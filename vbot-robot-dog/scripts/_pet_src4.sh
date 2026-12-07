#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta

echo "===== 1) 所有 sm / function / user 相关话题 ====="
$A topic list 2>&1 | grep -iE 'sm|function|user|event|touch' | head -30

echo
echo "===== 2) node.log 08:06 前后 60 行（谁发起 laydown）====="
grep -n '08:0[5-7]' /userdata/vbot/robot_dog/node.log | tail -40

echo
echo "===== 3) 电量 / 是否在充电 ====="
timeout 6 $A topic echo --count 1 /bms_state 2>&1 | grep -iE 'battery|current|voltage|charging|soc|power' | head -20

echo
echo "===== 4) /system/sm_status 里的 trigger / reason 字段全貌 ====="
timeout 6 $A topic echo --count 1 /system/sm_status 2>&1 | head -60
