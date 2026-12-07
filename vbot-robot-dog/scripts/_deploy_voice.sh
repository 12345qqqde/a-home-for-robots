#!/usr/bin/env bash
set -u
source /tmp/dog_env.sh 2>/dev/null
pkill -f dog_voice.py 2>/dev/null
sleep 1
cd /tmp
nohup python3 /tmp/dog_voice.py > /tmp/dog_voice.log 2>&1 &
BPID=$!
echo "launched pid=$BPID"
sleep 3
echo "--- health ---"
curl -s --max-time 3 http://127.0.0.1:8767/api/health; echo
echo "--- log ---"
tail -5 /tmp/dog_voice.log
echo "--- proc ---"
ps aux | grep dog_voice | grep -v grep | awk '{print $2, $11, $12}'
