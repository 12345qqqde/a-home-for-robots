#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null
echo "=== bridge / ros 相关进程 ==="
ps aux 2>/dev/null | grep -iE 'bridge|rmw|zenoh|ros2|aorta' | grep -v grep | head -25
echo ""
echo "=== 环境变量 ==="
echo "RMW=$RMW_IMPLEMENTATION DOMAIN=$ROS_DOMAIN_ID LOCALHOST=$ROS_LOCALHOST_ONLY"
echo "ZENOH=$ZENOH_SESSION_CONFIG_URI"
echo ""
echo "=== ros2 daemon 状态 ==="
timeout 15 ros2 daemon status 2>&1 | head -5
echo ""
echo "=== 重启 daemon 后再列 ==="
timeout 15 ros2 daemon stop >/dev/null 2>&1
sleep 2
timeout 25 ros2 topic list 2>&1 | head -30