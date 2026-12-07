#!/bin/bash
echo "=== srv files ==="
ls /opt/vita/aorta/ros/peripheral_msgs/srv/ 2>/dev/null
echo "=== PlayEmotion.srv ==="
cat /opt/vita/aorta/ros/peripheral_msgs/srv/PlayEmotion.srv 2>/dev/null
echo "=== emotion enums ==="
grep -rn "EMOTION" /opt/vita/aorta/ros/peripheral_msgs/msg/*.msg 2>/dev/null | head -20
ls /opt/vita/aorta/ros/peripheral_msgs/msg/ 2>/dev/null | head -20