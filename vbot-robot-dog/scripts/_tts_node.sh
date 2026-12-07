#!/bin/bash
echo "=== 全部进程(找语音/音频节点) ==="
ps -eo pid,comm,args 2>/dev/null | grep -iE 'speech|audio|voice|tts|nlp|dialog|baidu|aispeech|unified' | grep -v grep | grep -vE 'record|dog_voice|_tts|startup_guard' | head -12
echo "=== /app 下语音相关 ==="
ls /app/ 2>/dev/null | head -30
echo "=== 语音日志文件 ==="
find /userdata /app /var/log /tmp -iname "*speech*log*" -o -iname "*tts*log*" -o -iname "*voice*log*" 2>/dev/null | head -6
echo "=== set_speak 完整回执 ==="
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
/opt/vita/aorta/bin/aorta service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"你好世界"}' 2>&1 | head -20
