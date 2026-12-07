#!/bin/bash
D=/opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg
for f in SleepCommand WakeUpDecision WakeUpEvent WakeUpSource; do
  echo "##### $f.msg"
  cat $D/$f.msg 2>/dev/null | grep -vE "^#|^$" | head -18
  echo
done
echo "===== 服务列表（system 相关）===="
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
timeout 10 aorta service list 2>&1 | grep -iE "system|power|sleep|wake|state" | head -12
