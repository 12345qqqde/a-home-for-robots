#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== 连调三次 request_type=3，看是否为开关 ==="
for i in 1 2 3; do
  aorta service call /speech_control '{"request_type":3}' -t 5 2>&1 \
    | grep -E 'message:|cmd_recognition' | head -3
  echo "  ."
done
echo
echo "=== 连调两次 request_type=4 ==="
for i in 1 2; do
  aorta service call /speech_control '{"request_type":4}' -t 5 2>&1 \
    | grep -E 'message:|chat_function' | head -3
  echo "  ."
done
echo
echo "=== 当前状态 ==="
aorta service call /speech_control '{"request_type":1}' -t 5 2>&1 | grep -E 'message:|recognition' | head -3
aorta service call /speech_control '{"request_type":2}' -t 5 2>&1 | grep -E 'message:|chat_function' | head -3
