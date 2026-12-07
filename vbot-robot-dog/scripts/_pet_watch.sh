#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta

echo "===== 1) 当前姿态 ====="
timeout 6 $A topic echo --count 1 /locomotion/status 2>&1 | head -20

echo
echo "===== 2) 连续观察 20s：姿态/动作有没有自己变 ====="
timeout 20 $A topic echo /locomotion/status 2>&1 | grep -E 'posture|motion|current_action|heartbeat' | head -30

echo
echo "===== 3) 20s 内 body_action_status（谁在发起动作）====="
timeout 20 $A topic echo /locomotion/body_action_status 2>&1 | head -30

echo
echo "===== 4) 20s 内 action_report ====="
timeout 20 $A topic echo /locomotion/action_report 2>&1 | head -30

echo
echo "===== 5) node.log 最近 15 行 ====="
tail -15 /userdata/vbot/robot_dog/node.log
