#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== USB音频设备 ==="
aplay -l 2>/dev/null | head -12
echo "=== 语音/TTS节点进程(全) ==="
ps aux 2>/dev/null | grep -iE 'speech|tts|baidu|voice|nlp|dialog' | grep -v grep | grep -v record | head -8
echo "=== volume_control 服务定义 ==="
$A service info /volume_control 2>/dev/null | head -25
echo "=== 试设音量 ==="
$A service call /volume_control '{"volume":80}' 2>&1 | grep -iE 'status|message|volume' | head -3
echo "=== audio话题(全list) ==="
$A topic list 2>/dev/null | grep -iE 'audio|voice|pcm' | head
