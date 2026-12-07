#!/bin/bash
echo "=== grep enum constants ==="
grep -rniE "HAPPY|SAD|ANGRY|SHY|SURPRISE|IDLE_EMO|EMOTION_" /opt/vita/aorta/ros/peripheral_msgs/include 2>/dev/null | grep -viE "cpp|builder|type_support" | head -25
echo "=== msg dir ==="
ls /opt/vita/aorta/ros/peripheral_msgs/ 2>/dev/null
echo "=== find srv defs anywhere ==="
find /opt/vita/aorta -name "*.srv" 2>/dev/null | head -20