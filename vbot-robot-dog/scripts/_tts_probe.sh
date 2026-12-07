#!/bin/bash
source /opt/vita/aorta/edu/env.sh 2>/dev/null
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 音量服务 schema ==="
$A service type /volume_control 2>/dev/null | head -30
echo "=== 语音服务列表 ==="
$A service list 2>/dev/null | grep -iE 'volume|speech|speak|audio' | head
echo "=== 说话同时抓 play_pcm 4秒 ==="
( timeout 5 $A topic echo /audio/play_pcm 2>/dev/null | head -c 200 ) &
sleep 0.5
$A service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"测试声音，一二三"}' 2>&1 | grep -iE 'status|message' | head -3
wait
echo "=== voice/event 抓 TTS 事件 4秒 ==="
timeout 5 $A topic echo /voice/event 2>/dev/null | grep -iE 'tts|phase|provider|event_type' | head -8
