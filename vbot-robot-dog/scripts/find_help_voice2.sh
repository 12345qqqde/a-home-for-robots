#!/bin/bash
cd /userdata/vbot/robot_dog 2>/dev/null && . ./env.sh >/dev/null 2>&1
echo "==== speech_msgs 定义 ===="
find /opt/vita/aorta/ros/speech_msgs/share -name '*.msg' -o -name '*.srv' 2>/dev/null | head -30
echo "==== 话题里带 speech/safe/stuck/event ===="
timeout 20 ros2 topic list 2>/dev/null | grep -iE 'speech|safe|stuck|event|status|help|voice' | head -30
echo "==== 全盘找中文播报文本 ===="
grep -rlI -e '救救' -e '出不去' /opt /oem /app /userdata /etc 2>/dev/null | head -10
echo "==== 二进制里找 ===="
for f in $(find /opt/vita -maxdepth 4 -type f -perm -u+x 2>/dev/null | head -60); do
  if strings "$f" 2>/dev/null | grep -qE '救救|出不去'; then echo "HIT $f"; fi
done
