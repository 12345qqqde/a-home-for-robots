#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta
echo "=== runtime_control 服务类型 ==="
timeout 12 $A service type /locomotion/runtime_control 2>&1 | head -10
echo ""
echo "=== set_run_mode 服务类型 ==="
timeout 12 $A service type /locomotion/set_run_mode 2>&1 | head -10
echo ""
echo "=== 全部话题里带 vel 的 ==="
timeout 15 ros2 topic list 2>&1 | grep -iE 'vel|cmd|twist' | head -20
echo ""
echo "=== 全部话题数 ==="
timeout 15 ros2 topic list 2>&1 | wc -l
echo ""
echo "=== bridge 节点 ==="
timeout 15 ros2 node list 2>&1 | head -20