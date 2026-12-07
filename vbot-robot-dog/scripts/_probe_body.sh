#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== A. 全部服务 ==="
aorta service list 2>/dev/null | head -60

echo "=== B. body_action_status 内容 ==="
timeout 5 aorta topic echo /locomotion/body_action_status 2>/dev/null | head -c 1200
echo ""

echo "=== C. BodyAction 相关消息/服务定义 ==="
find /opt/vita/aorta/ros -iname "*body*action*" 2>/dev/null | grep -E "\.(srv|msg)$" | head -10
find /opt/vita/aorta/ros -iname "*BodyAction*.srv" -o -iname "*BodyAction*.msg" 2>/dev/null | head -6

echo "=== D. 动作库关键词（body action / trick / skill） ==="
grep -rliE "body_action|BodyAction|shake_hand|handshake" /opt/vita/aorta/ros --include=*.srv --include=*.msg --include=*.json 2>/dev/null | head -12
