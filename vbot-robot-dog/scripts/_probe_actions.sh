#!/bin/bash
# 勘察狗的动作库：是否存在「握手/伸爪/击掌」这类肢体动作（而非屏幕表情）
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== 1. atom 预设目录 ==="
find /opt/vita -name "move_param.json" 2>/dev/null | head -3
D=$(find /opt/vita -name "move_param.json" 2>/dev/null | head -1 | xargs dirname 2>/dev/null)
echo "atom dir: $D"
ls "$D" 2>/dev/null | head -60

echo "=== 2. base_action 枚举全集 ==="
grep -rhoE "base_action\.[A-Z_]+" /opt/vita 2>/dev/null | sort -u | head -60

echo "=== 3. 握手/击掌/伸爪 关键词 ==="
grep -rliE "shake_hand|hand_shake|high_five|give_paw|paw|握手|击掌|伸爪" /opt/vita 2>/dev/null | head -20

echo "=== 4. 动作/技能类服务 ==="
aorta service list 2>/dev/null | grep -iE "action|skill|trick|motion|gesture|posture|display|locomotion" | head -40

echo "=== 5. play_emotion 的 mode 枚举说明 ==="
grep -rniE "HIGH_FIVE|SHAKE|GREET|mode.*34|emotion" /opt/vita --include=*.md --include=*.txt --include=*.json 2>/dev/null | head -25
