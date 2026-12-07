#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
pkill -f 'python3 /tmp/dog_voice.py' 2>/dev/null
sleep 1
setsid nohup python3 /tmp/dog_voice.py > /tmp/dog_voice.log 2>&1 < /dev/null &
sleep 2
echo "--- ps ---"
pgrep -af "dog_voice" | grep -v grep | head -3
echo "--- health ---"
curl -s -m 5 http://127.0.0.1:8767/api/health
echo
echo "--- log ---"
tail -3 /tmp/dog_voice.log
