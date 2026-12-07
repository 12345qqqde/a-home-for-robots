#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta
echo "=== locomotion 相关服务 ==="
$A service list 2>/dev/null | grep -iE 'locomotion|vel|motion|gait|control' | head -40
echo ""
echo "=== /vel_cmd 话题信息 ==="
timeout 15 ros2 topic info /vel_cmd -v 2>&1 | head -45
echo ""
echo "=== locomotion 状态 ==="
timeout 8 $A topic echo /locomotion_state 2>&1 | head -25