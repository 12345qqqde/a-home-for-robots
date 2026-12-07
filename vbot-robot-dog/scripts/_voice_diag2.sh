#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
echo "=== voice 进程 ==="
pgrep -af dog_voice.py | grep -v pgrep | head -2
echo "=== 重启 voice ==="
pkill -f dog_voice.py 2>/dev/null
sleep 1
cd /tmp && nohup python3 dog_voice.py >/tmp/dog_voice.log 2>&1 &
sleep 3
echo "health:"
curl -s -m 5 http://127.0.0.1:8767/api/health
echo
echo "=== 姿态/电量 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state -o /tmp/_st.json
python3 - <<'PY'
import json
d=json.load(open('/tmp/_st.json'))
print('top keys:', list(d.keys()))
print('posture:', d.get('locomotion',{}).get('posture'))
for k in ('battery','power','battery_percent','soc'):
    if k in d: print(k, d[k])
lo=d.get('locomotion',{})
print('loco keys:', list(lo.keys()))
for k in ('battery','battery_percent','soc','power'):
    if k in lo: print('loco.'+k, lo[k])
PY
echo "=== voice log tail ==="
tail -4 /tmp/dog_voice.log
