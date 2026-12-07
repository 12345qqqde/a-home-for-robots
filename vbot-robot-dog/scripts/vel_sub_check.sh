#!/bin/bash
. /userdata/vbot/robot_dog/env.sh 2>/dev/null
C="curl -s --max-time 8"
$C -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8766/api/auto/start >/dev/null
sleep 5
echo "=== auto + vel ==="
$C http://127.0.0.1:8766/api/auto > /tmp/_a.json
python3 - <<'PY'
import json
d = json.load(open('/tmp/_a.json'))
print('vel:', json.dumps(d.get('vel'), ensure_ascii=False))
print('out:', d.get('out'), 'block:', d.get('block'), 'charging:', d.get('charging'))
print('hz:', d.get('hz_l0'), d.get('hz_l1'))
PY
echo ""
echo "=== ros2 topic list（等 discovery 20s）==="
timeout 25 ros2 topic list 2>&1 | head -30
echo ""
echo "=== /vel_cmd info ==="
timeout 20 ros2 topic info /vel_cmd -v 2>&1 | head -40