#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
A=/opt/vita/aorta/bin/aorta
LOG=/userdata/vbot/robot_dog/node.log

echo "===== 1) 今天 07:00 之后的 SAFE_LAYDOWN / 躺下事件 ====="
grep -nE '^\[dog_node 0[7-9]:' "$LOG" | grep -iE 'laydown|lay_down|趴|躺|down' | head -30

echo
echo "===== 2) 今天的 action.finished 全部（含 reason）====="
grep -E '^\[dog_node 0[7-9]:' "$LOG" | grep -E 'action.started|action.finished' | tail -40

echo
echo "===== 3) node.log 里与头/触摸/uwb 相关的行（今天）====="
grep -E '^\[dog_node 0[7-9]:' "$LOG" | grep -iE 'head|touch|uwb|servo' | tail -40

echo
echo "===== 4) node.log 最后 30 行（现在在干什么）====="
tail -30 "$LOG"

echo
echo "===== 5) 当前姿态/动作快照 ====="
timeout 6 $A service call /locomotion/status '{}' 2>&1 | head -20
