#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 退出低功耗语音抑制(14) ==="
$A service call /speech_control '{"request_type":14,"enable":false,"mode":0}' 2>&1 | grep -iE 'status|message' | head -2
echo "=== 退出动作模式(8) ==="
$A service call /speech_control '{"request_type":8,"enable":false,"mode":0}' 2>&1 | grep -iE 'status|message' | head -2
echo "=== 开闲聊(4) ==="
$A service call /speech_control '{"request_type":4,"enable":true,"mode":0}' 2>&1 | grep -iE 'status|message' | head -2
echo "=== 说话+抓事件8秒 ==="
( timeout 9 $A topic echo /voice/event 2>/dev/null | grep -iE 'payload_type|phase|tts|error|reject' | head -12 ) &
sleep 1
$A service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"你好，我能说话了"}' 2>&1 | grep -iE 'status|message' | head -2
wait
echo "=== 当前姿态 ==="
curl -s -m 5 http://127.0.0.1:8766/api/state 2>/dev/null | python3 -c "import sys,json;d=json.load(sys.stdin);print('posture',d.get('locomotion',{}).get('posture'),'motion',d.get('locomotion',{}).get('motion'))" 2>/dev/null
