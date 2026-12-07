#!/usr/bin/env bash
source /tmp/dog_env.sh 2>/dev/null
echo "--- collector state ---"
curl -s -m 5 http://127.0.0.1:8766/api/state > /tmp/_st.json
python3 - <<'EOF'
import json
try:
    d = json.load(open('/tmp/_st.json'))
except Exception as e:
    print('state parse err', e); raise SystemExit
l = d.get('locomotion') or {}
print('posture=', l.get('posture'), 'motion=', l.get('motion'), 'action=', l.get('current_action'))
print('pose=', d.get('pose'))
b = d.get('bms') or {}
print('soc=', b.get('soc'), 'charging=', b.get('charging'))
print('lidar=', (d.get('lidar_meta') or {}).get('n'))
print('errors=', d.get('errors'))
EOF
echo "--- dog_voice ---"
pgrep -af dog_voice | grep -v grep | head -2
echo "--- speech log tail ---"
tail -4 /tmp/dog_voice.log 2>/dev/null
