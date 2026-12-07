#!/bin/bash
# 验证「击掌/高五」到底是屏幕动画还是真抬爪：对比播放前后 /lowlevel/servo_status
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== 姿态 ==="
timeout 10 curl -s http://127.0.0.1:8766/api/state 2>/dev/null | python3 -c "
import sys,json
d=json.load(sys.stdin); l=d.get('locomotion',{})
print('posture',l.get('posture'),'| run_mode',l.get('run_mode'),'| enable',l.get('control_enable'))
print('battery',d.get('battery',{}).get('soc'))" 2>&1 | head -5

echo "=== servo_status 消息结构（基线 3 秒） ==="
timeout 4 aorta topic echo /lowlevel/servo_status > /tmp/servo_before.txt 2>&1
head -c 900 /tmp/servo_before.txt
echo ""
echo "bytes_before=$(wc -c < /tmp/servo_before.txt)"

echo "=== 播放 HIGH_FIVE (mode=34) ==="
timeout 20 aorta service call /display_node/play_emotion '{"target_state":1,"req_id":"hf_probe","pre_check":false,"mode":34,"duration_ms":-1}' 2>&1 | grep -E "status|message|success" | head -5

echo "=== 播放中采样 6 秒 ==="
timeout 7 aorta topic echo /lowlevel/servo_status > /tmp/servo_during.txt 2>&1
echo "bytes_during=$(wc -c < /tmp/servo_during.txt)"
head -c 900 /tmp/servo_during.txt
