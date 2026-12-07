#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== 狗能否上外网(百度TTS需联网) ==="
timeout 6 ping -c 2 -W 2 223.5.5.5 2>&1 | tail -2
timeout 6 ping -c 2 -W 2 www.baidu.com 2>&1 | tail -2
echo "=== 语音相关进程 ==="
ps aux 2>/dev/null | grep -iE 'baidu|speech|tts|audio' | grep -v grep | head -6
echo "=== 音频话题 ==="
$A topic list 2>/dev/null | grep -iE 'audio|voice|speech|pcm|speak' | head
echo "=== 音量(试 volume_control) ==="
$A service call /volume_control '{"request_type":0}' 2>&1 | grep -iE 'status|volume|level|message' | head -4
