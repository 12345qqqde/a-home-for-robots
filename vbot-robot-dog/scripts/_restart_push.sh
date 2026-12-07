#!/bin/bash
# Restart the H265 push from dog -> laptop.
# NOTE: never pkill -f with a pattern that also appears in this script's own command line:
# ssh runs the command through a shell whose argv contains it, so the pattern matches and
# the session kills itself (exit 1 with no output). Match on the interpreter+path instead
# and skip our own PID.
LAPTOP="${1:-192.168.43.4}"
PORT="${2:-9110}"

echo "== before =="
ps -ef | grep -F "/tmp/dog_h265_push.py" | grep -v grep

SELF=$$
for p in $(ps -ef | grep -F "dog_h265_push.py" | grep -v grep | awk '{print $2}'); do
  [ "$p" = "$SELF" ] && continue
  echo "kill $p"
  kill -9 "$p" 2>/dev/null
done
sleep 2

cd /tmp || exit 1
nohup python3 /tmp/dog_h265_push.py "$LAPTOP" "$PORT" q 0 > /tmp/push2.log 2>&1 &
sleep 6

echo "== after =="
ps -ef | grep -F "/tmp/dog_h265_push.py" | grep -v grep
echo "== log =="
tail -8 /tmp/push2.log 2>/dev/null
