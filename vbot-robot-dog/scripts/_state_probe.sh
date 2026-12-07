#!/usr/bin/env bash
curl -s --max-time 4 http://127.0.0.1:8766/api/state > /tmp/_st.json
python3 - <<'PY'
import json
d = json.load(open('/tmp/_st.json'))
print('keys:', list(d.keys()))
for k in ('loco', 'locomotion', 'bms', 'pose', 'lidar', 'servo'):
    v = d.get(k)
    print(k, '=', json.dumps(v, ensure_ascii=False)[:300] if v is not None else None)
PY
