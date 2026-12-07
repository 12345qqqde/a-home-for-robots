#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== dog_voice.log tail ==="
tail -12 /tmp/dog_voice.log 2>/dev/null
echo "=== speech/volume services ==="
aorta service list 2>/dev/null | grep -iE "speak|speech|volume|audio|sound|mixer" | head -15
echo "=== dog_voice health ==="
curl -s http://127.0.0.1:8767/api/health
echo
echo "=== set_speak direct with volume check ==="
aorta service call /speech/set_speak '{"target_state":1,"mode":1,"human_language_text":"test speak"}' 2>&1 | grep -E "status:|message:|success:|error_code:" | head -4
