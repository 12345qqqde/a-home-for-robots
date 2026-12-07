#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
for rt in 10 11 12 13 14 15 16 17 18 19 20; do
  echo "--- request_type=$rt"
  aorta service call /speech_control "{\"request_type\":$rt}" -t 5 2>&1 \
    | grep -E 'status:|message:|recognition|chat_function|mode' | head -5
done
echo
echo "=== TTS 自检 ==="
aorta service call /speech/set_speak '{"mode":1,"human_language_text":"语音控制测试"}' -t 6 2>&1 | grep -E 'status:|message:' | head -3
