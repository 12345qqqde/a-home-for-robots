#!/bin/bash
# redeploy_collector.sh —— 换掉旧 collector（修了子进程泄漏），重启并自检
pkill -9 -f 'dog_collector.py' 2>/dev/null
pkill -9 -f 'aorta topic ec[h]o' 2>/dev/null
sleep 1
cd /tmp
setsid nohup python3 /tmp/dog_collector.py </dev/null >>/tmp/dog_collector.log 2>&1 &
disown
sleep 6
echo "=== PID ==="
pgrep -af 'dog_collector.py' | head -3
echo "=== THREADS ==="
ps -eL 2>/dev/null | wc -l
echo "=== STATE ==="
python3 - <<'PY'
import json, urllib.request
try:
    j = json.loads(urllib.request.urlopen('http://127.0.0.1:8766/api/state', timeout=12).read().decode())
    print('errors', j.get('errors'))
    print('pose', j.get('pose'))
    print('lidar_pts', len(j.get('lidar') or []))
    b = j.get('bms') or {}
    print('soc', b.get('soc'), 'charging', b.get('charging'), b.get('charge_state'))
    l = j.get('locomotion') or {}
    print('posture', l.get('posture'), 'motion', l.get('motion'), l.get('current_action'))
    print('left_len', j.get('left_len'), 'right_len', j.get('right_len'))
except Exception as e:
    print('ERR', type(e).__name__, e)
PY
echo "=== LOG TAIL ==="
tail -5 /tmp/dog_collector.log
echo "=== DONE ==="
