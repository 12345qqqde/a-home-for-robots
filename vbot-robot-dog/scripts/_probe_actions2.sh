#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== A. EmotionMethod 枚举全文 ==="
cat /opt/vita/aorta/ros/aorta_msgs/share/aorta_msgs/msg/EmotionMethod.msg 2>/dev/null | head -80

echo "=== B. 支持的表情列表（真机查询） ==="
timeout 20 aorta service call /display_node/get_supported_emotions '{}' 2>&1 | head -40

echo "=== C. head_action / lowlevel_action 服务定义 ==="
for s in HeadAction LowlevelAction; do
  f=$(find /opt/vita/aorta/ros -name "$s.srv" 2>/dev/null | head -1)
  echo "--- $s ($f) ---"; cat "$f" 2>/dev/null | head -50
done

echo "=== D. atom 预设真实位置 ==="
find / -name "move_param.json" -not -path "*/proc/*" 2>/dev/null | head -5
find / -type d -name "atom" -not -path "*/proc/*" 2>/dev/null | head -8
