#!/bin/bash
cd /root/ws
source /opt/ros/jazzy/setup.bash
source install/setup.sh
echo "=== 启动 launch 后台 ==="
ros2 launch robot_vision robot_vision.launch.py use_sim:=true dry_run:=true > /tmp/launch.log 2>&1 &
LP=$!
sleep 8
echo ""
echo "=== 活跃节点 ==="
ros2 node list 2>/dev/null | sort
echo ""
echo "=== 话题列表 ==="
ros2 topic list 2>/dev/null | sort
echo ""
echo "=== 关键话题的发布者/订阅者 ==="
for t in /camera/color /perception/depth_fused /perception/blocks /perception/block_poses /planning/grasp_pose /execution/status /supervisor/health /mission/state; do
  info=$(ros2 topic info $t 2>/dev/null | tr '\n' ' ')
  printf '  %-28s %s\n' "$t" "${info:-NOT FOUND}"
done
echo ""
echo "=== 采样 /perception/block_poses ==="
timeout 6 ros2 topic echo /perception/block_poses --once 2>&1 | head -25
echo ""
echo "=== 采样 /execution/status ==="
timeout 6 ros2 topic echo /execution/status --once 2>&1 | head -5
kill $LP 2>/dev/null
pkill -f robot_vision 2>/dev/null
echo ""
echo "=== 崩溃检查（Traceback 计数） ==="
grep -c Traceback /tmp/launch.log 2>/dev/null || echo 0
