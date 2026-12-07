#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== 1) 动作预设库在哪 ==="
for d in /userdata/vbot /opt/vita /opt/hobot /userdata; do
  [ -d "$d" ] || continue
  find "$d" -maxdepth 6 \( -name '*param*.json' -o -name '*action*' -o -name '*.csv' \) 2>/dev/null | head -40
done
echo "=== 2) 抬爪/握手/腿 关键词 ==="
grep -ril --include=*.json --include=*.py --include=*.yaml -e 'shake_hand' -e 'paw' -e 'hand_shake' -e 'lift_leg' -e 'raise_leg' -e 'front_leg' /userdata/vbot /opt/vita 2>/dev/null | head -20
echo "=== 3) BodyAction 消息定义 ==="
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/BodyActionMode.msg 2>/dev/null
cat /opt/vita/aorta/ros/function_msgs/share/function_msgs/msg/BodyActionStatus.msg 2>/dev/null | head -30
echo "=== 4) lowlevel_action srv ==="
cat /opt/vita/aorta/ros/lowlevel_msg/share/lowlevel_msg/srv/LowlevelAction.srv 2>/dev/null
echo "=== 5) 身体动作状态话题 ==="
timeout 6 aorta topic echo /locomotion/body_action_status 2>/dev/null | head -25
echo "=== 6) rcp 支持的动作清单 ==="
timeout 8 aorta service call /rcp/function_input '{}' 2>/dev/null | head -20
