#!/bin/bash
echo "=== EmotionCommand.msg ==="
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/EmotionCommand.msg 2>/dev/null
echo "=== EmotionMethod.msg ==="
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/EmotionMethod.msg 2>/dev/null
echo "=== peripheral srv list ==="
ls /opt/vita/aorta/ros/peripheral_msgs/share/peripheral_msgs/srv/ 2>/dev/null | grep -iE "emotion|display|play" 
echo "=== play_emotion srv ==="
cat /opt/vita/aorta/ros/peripheral_msgs/share/peripheral_msgs/srv/PlayEmotion*.msg 2>/dev/null