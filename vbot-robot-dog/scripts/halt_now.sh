#!/bin/bash
# 立即停车 + 确认没有残留的行走循环
curl -s -X POST -d '{}' http://127.0.0.1:8766/api/vel/stop; echo
pkill -9 -f vel_walk.py 2>/dev/null
pkill -9 -f sparse_walk.py 2>/dev/null
sleep 1
echo "--- 残留行走进程数 ---"
ps aux | grep -E 'vel_walk|sparse_walk' | grep -v grep | wc -l
echo "--- 本体状态 ---"
timeout 8 curl -s http://127.0.0.1:8766/api/state > /tmp/_s.json
python3 - <<'PY'
import json
j = json.load(open('/tmp/_s.json'))
print('locomotion', j.get('locomotion'))
print('pose', j.get('pose'))
PY