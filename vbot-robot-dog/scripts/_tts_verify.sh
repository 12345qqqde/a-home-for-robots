#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 唤醒TTS ==="
$A service call /speech_control '{"request_type":14,"enable":false,"mode":0}' 2>&1 | grep -i message | head -1
$A service call /speech_control '{"request_type":8,"enable":false,"mode":0}' 2>&1 | grep -i message | head -1
echo "=== 抓事件+说话 ==="
( timeout 9 $A topic echo /voice/event 2>/dev/null | grep -iE 'payload_type|phase' | head -10 ) &
sleep 1
$A service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"我现在能说话了吗"}' 2>&1 | grep -iE 'status|message' | head -2
wait
echo "=== 音量 ==="
$A service call /volume_control '{"request_type":1}' 2>&1 | grep -iE 'volume|value|status' | head -3
