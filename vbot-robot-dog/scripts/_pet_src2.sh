#!/bin/bash
echo "===== A) 狗上全盘搜「好舒服」/ 摸头 相关脚本 ====="
grep -rln -E '好舒服|再摸摸' /userdata /tmp /opt/vita/edu 2>/dev/null | grep -v '\.mcap' | head -10
echo "[done]"

echo
echo "===== B) 当前跑着的 python 全清单（含启动时间）====="
ps -eo pid,etime,args | grep -E 'python3? ' | grep -v grep

echo
echo "===== C) 谁在往 /rcp/execute_task 发任务：看 node.log 最近带 goal 的行 ====="
tail -300 /userdata/vbot/robot_dog/node.log | grep -iE 'rcp|goal|execute_task|lowlevel|laydown|down' | tail -25

echo
echo "===== D) /locomotion/body_action_status 与 action_report 监听 10s（看谁发起）====="
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
timeout 10 /opt/vita/aorta/bin/aorta topic echo /locomotion/body_action_status 2>&1 | head -40

echo
echo "===== E) 头触摸话题有没有持续计数 ====="
timeout 6 /opt/vita/aorta/bin/aorta topic echo /servo/status 2>&1 | head -25
