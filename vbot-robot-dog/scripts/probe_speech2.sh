#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== 试探 5..9 ==="
for rt in 5 6 7 8 9; do
  echo "--- request_type=$rt"
  aorta service call /speech_control "{\"request_type\":$rt}" -t 5 2>&1 | grep -E 'status:|message:|recognition|chat_function|mode' | head -6
done
echo
echo "=== 尝试恢复：request_type=3 + cmd_recognition_mode=1 ==="
aorta service call /speech_control '{"request_type":3,"cmd_recognition_mode":1}' -t 5 2>&1 | grep -E 'status:|message:|recognition|mode' | head -6
echo
echo "=== 尝试恢复：request_type=4 + chat_function_status=true ==="
aorta service call /speech_control '{"request_type":4,"chat_function_status":true}' -t 5 2>&1 | grep -E 'status:|message:|chat_function|recognition' | head -6
echo
echo "=== 最终状态：request_type=1 / 2 ==="
for rt in 1 2; do aorta service call /speech_control "{\"request_type\":$rt}" -t 5 2>&1 | grep -E 'message:|recognition|chat_function|mode' | head -6; done
