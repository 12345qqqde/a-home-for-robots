#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null
A=/opt/vita/aorta/bin/aorta
call() { echo "--- $1 $2"; timeout 12 $A service call "$1" "$2" 2>&1 | head -6; echo; }
call /locomotion/runtime_control '{}'
call /locomotion/runtime_control '{"probe":1}'
call /locomotion/runtime_control '{"mode":0}'
call /locomotion/runtime_control '{"enable":true}'
call /locomotion/runtime_control '{"source":0}'
call /locomotion/set_run_mode '{"probe":1}'
echo "=== 当前 locomotion 状态 ==="
curl -s --max-time 8 http://127.0.0.1:8766/api/state > /tmp/_s.json
python3 - <<'PY'
import json
d = json.load(open('/tmp/_s.json'))
print('locomotion:', json.dumps(d.get('locomotion'), ensure_ascii=False))
print('bms:', json.dumps(d.get('bms'), ensure_ascii=False))
print('sm:', json.dumps(d.get('sm'), ensure_ascii=False)[:300])
PY