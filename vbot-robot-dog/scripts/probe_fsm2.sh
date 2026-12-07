#!/bin/bash
# 查 /locomotion/runtime_control（aorta_msgs/srv/RuntimeControl）与
# /locomotion/set_run_mode（function_msgs/srv/SetRunMode）的请求字段。
# 用法：bash /tmp/probe_fsm2.sh
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
source /userdata/vbot/robot_dog/env.sh 2>/dev/null

echo "=== RuntimeControl 请求定义 ==="
timeout 15 ros2 interface show aorta_msgs/srv/RuntimeControl 2>&1 | head -60
echo
echo "=== SetRunMode 请求定义 ==="
timeout 15 ros2 interface show function_msgs/srv/SetRunMode 2>&1 | head -40
echo
echo "=== /locomotion/status 当前内容 ==="
timeout 15 ros2 topic echo --once /locomotion/status 2>&1 | head -40
echo
echo "=== /locomotion/event 抓 6 秒 ==="
timeout 6 ros2 topic echo /locomotion/event 2>&1 | head -60
echo
echo "=== 现有 run_mode 试探（只读式：先看能不能问出当前值）==="
timeout 12 ros2 service call /locomotion/set_run_mode function_msgs/srv/SetRunMode "{mode: 0}" 2>&1 | head -20
