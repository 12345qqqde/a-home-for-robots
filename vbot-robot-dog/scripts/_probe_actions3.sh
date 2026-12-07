#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== A. LowlevelAction.srv 全文 ==="
cat /opt/vita/aorta/ros/software_msgs/share/software_msgs/srv/LowlevelAction.srv 2>/dev/null

echo "=== B. 动作 CSV / 轨迹文件 ==="
find /opt/vita /userdata /opt -name "*.csv" 2>/dev/null | grep -iE "action|traj|motion|head|leg|paw" | head -30
find / -type d -iname "*action*" -not -path "/proc/*" -not -path "/sys/*" 2>/dev/null | head -20

echo "=== C. 139 个表情里与手/爪/握手相关 ==="
timeout 20 aorta service call /display_node/get_supported_emotions '{}' 2>/dev/null | grep -iE "hand|paw|shake|five|greet|hi|wave|salut" | head -30

echo "=== D. atom 预设目录 ==="
find / -name "move_param.json" -not -path "/proc/*" 2>/dev/null | head -3
find / -type d -name atom -not -path "/proc/*" 2>/dev/null | head -5

echo "=== E. 表情全表（前 140 行） ==="
timeout 20 aorta service call /display_node/get_supported_emotions '{}' 2>/dev/null | grep -oE '"[0-9]{3}_[A-Za-z_]+"' | sort -u | head -145
