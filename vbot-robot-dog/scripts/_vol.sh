#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== set volume 75 ==="
aorta service call /volume_control '{"volume":75}' 2>&1 | grep -E "status:|message:|current_volume|success" | head -5
echo "=== try level key if failed ==="
aorta service call /volume_control '{"level":75}' 2>&1 | grep -E "status:|message:|current_volume" | head -5
echo "=== speak test ==="
aorta service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"你好，我是小狗，现在能听见了"}' 2>&1 | grep -E "status:|message:" | head -3
