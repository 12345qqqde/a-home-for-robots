#!/bin/bash
echo "=== 坐下(22s超时) ==="
curl -s -m 40 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"sit"}'
echo
sleep 1
echo "=== 抬左爪(22s超时) ==="
curl -s -m 40 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"paw","value":"left"}'
echo
echo "=== 姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); l=d.get('locomotion') or {}; b=d.get('bms') or {}; print('posture',l.get('posture'),'motion',l.get('motion'),'charging',b.get('charging'))"
