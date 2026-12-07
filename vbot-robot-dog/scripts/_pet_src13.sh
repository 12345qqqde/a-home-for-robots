#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
LOG=/userdata/vbot/robot_dog/node.log

echo "===== 1) node.log 07:30~07:55 全部行 ====="
grep -anE '\[dog_node 07:(3[0-9]|4[0-9]|5[0-5])' $LOG | sed 's/^[0-9]*://' | tail -60

echo
echo "===== 2) node.log 里今天 LAYDOWN/POSTURE 姿态变化记录 ====="
grep -anE 'posture|LYING|STANDING|LAYDOWN' $LOG | tail -20
