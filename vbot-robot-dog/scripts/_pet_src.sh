#!/bin/bash
# 查清「摸头互动」到底是谁触发的：固件自带 vs 我们的脚本
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta

echo "===== 1) /uwb/head_touch 有没有消息（8s）====="
timeout 8 $A topic echo /uwb/head_touch 2>&1 | head -30
echo "[rc=$?]"

echo
echo "===== 2) /voice/event 最近事件（6s，看有没有固件自己发起的互动）====="
timeout 6 $A topic echo /voice/event 2>&1 | head -40

echo
echo "===== 3) 固件里所有和 touch/pet/摸 相关的预设文件 ====="
grep -rln -iE 'touch|pet|stroke|摸' /opt/vita/aorta/ 2>/dev/null | grep -viE '\.pyc|node_modules' | head -20

echo
echo "===== 4) 固件 rcp 预设清单（看有没有摸头互动预设）====="
ls /opt/vita/aorta/edu/ 2>/dev/null | head -40
echo "--- shared preset dirs"
find /opt/vita/aorta -maxdepth 4 -type d -iname '*preset*' -o -maxdepth 4 -type d -iname '*atom*' 2>/dev/null | head -20

echo
echo "===== 5) 当前有没有人往 lowlevel_action 发 laydown：查 systemd / 常驻脚本 ====="
ps -eo pid,etime,args | grep -iE 'touch|pet|interact' | grep -v grep | head -10
echo "--- 近 30 分钟 node.log 里的 laydown / touch 事件"
grep -E 'SAFE_LAYDOWN|touch|pet' /userdata/vbot/robot_dog/node.log | tail -20

echo
echo "===== 6) 本体 SM 状态 + 是否 in_power_saving ====="
timeout 6 $A service call /system/get_sm_status 2>&1 | head -20

echo
echo "===== 7) 有没有 /uwb 相关服务 ====="
$A service list 2>&1 | grep -iE 'uwb|touch|pet' | head -10
