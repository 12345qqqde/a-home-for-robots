#!/bin/bash
# 听固件自己的安全事件：狗拒绝动 / 判定被困，到底是谁在说话
cd /userdata/vbot/robot_dog && . ./env.sh >/dev/null 2>&1
echo "==== /locomotion/event 定义 ===="
timeout 15 ros2 interface show $(timeout 15 ros2 topic type /locomotion/event 2>/dev/null) 2>/dev/null | head -40
echo "==== /voice/event 定义 ===="
timeout 15 ros2 interface show $(timeout 15 ros2 topic type /voice/event 2>/dev/null) 2>/dev/null | head -40
echo "==== 监听 12s ===="
timeout 12 ros2 topic echo /locomotion/event 2>/dev/null | head -60
echo "---- voice ----"
timeout 8 ros2 topic echo /voice/event 2>/dev/null | head -40
echo "---- asr ----"
timeout 6 ros2 topic echo /speech/asr_result 2>/dev/null | head -20
