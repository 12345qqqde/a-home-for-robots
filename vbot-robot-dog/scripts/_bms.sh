#!/bin/bash
curl -s -m 6 http://127.0.0.1:8766/api/state -o /tmp/_st.json
python3 - <<'PY'
import json
d=json.load(open('/tmp/_st.json'))
print('BMS:', json.dumps(d.get('bms',{}),ensure_ascii=False)[:400])
print('posture:', d.get('locomotion',{}).get('posture'))
PY
