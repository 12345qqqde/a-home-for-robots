#!/bin/bash
echo "=== /tmp/dog_env.sh 还在吗 ==="
ls -la /tmp/dog_env.sh 2>&1 | head -2
echo "=== 采集器 ==="
pgrep -fc dog_collector
echo "=== 重启采集器 ==="
pkill -f dog_collector 2>/dev/null; sleep 1
cd /tmp
setsid nohup python3 /tmp/dog_collector.py > /tmp/collector.log 2>&1 < /dev/null &
sleep 12
pgrep -fc dog_collector
tail -3 /tmp/collector.log
echo "=== 唤醒 + 站起来 ==="
source /tmp/dog_env.sh
aorta service call /system/power_saving/enable '{}' 2>&1 | grep -E "status:|message:" | head -2
sleep 2
aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | grep -E "status:|message:" | head -2
sleep 2
aorta service call /locomotion/set_run_mode '{"mode":0}' 2>&1 | grep -E "status:|message:" | head -2
sleep 4
echo "=== 姿态 ==="
aorta topic echo /locomotion/status --count 1 2>&1 | grep -E "posture|motion|current_action"
