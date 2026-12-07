#!/bin/bash
echo "===== 全盘搜 PowerSavingEnable"
grep -rl "PowerSavingEnable" /opt /app /app_param 2>/dev/null | head -10
echo
echo "===== system 目录下 srv"
ls /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/srv/ 2>/dev/null | grep -i "power\|system\|wake\|sleep"
echo
echo "===== 全部 system 相关 msg"
ls /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/ 2>/dev/null | grep -i "power\|sleep\|wake"
echo
echo "===== 试 srv"
for f in /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/srv/*ower*.srv /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/srv/*ystem*.srv; do
  [ -f "$f" ] && { echo "### $f"; sed -n '1,40p' "$f"; echo; }
done
