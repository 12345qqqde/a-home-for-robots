#!/bin/bash
# 验证失联保护：给一次前进速度，然后故意不再发指令，看狗是否自动停
echo "=== 1. 发一次 vx=0.22，之后故意失联 ==="
curl -s -X POST -H 'Content-Type: application/json' -d '{"vx":0.22,"wz":0.0}' http://127.0.0.1:8766/api/vel
echo
python3 - <<'PY'
import json, time, urllib.request
def pose():
    j = json.loads(urllib.request.urlopen('http://127.0.0.1:8766/api/state', timeout=8).read())
    p = j.get('pose') or {}
    l = j.get('locomotion') or {}
    return p.get('x', 0), p.get('y', 0), l.get('motion')
import math
x0, y0, m0 = pose()
print('  发令后 t=0.0s  pose(%.3f,%.3f) motion=%s' % (x0, y0, m0))
for t in (0.3, 0.8, 1.5, 2.5, 4.0):
    time.sleep(t if t == 0.3 else 0.0)
    x, y, m = pose()
    print('  t=%.1fs  pose(%.3f,%.3f) motion=%s  累计位移%.3fm' % (
        t, x, y, m, math.hypot(x - x0, y - y0)))
    if t < 4.0:
        time.sleep(0.5)
xa, ya, _ = pose()
time.sleep(3.0)
xb, yb, mb = pose()
drift = math.hypot(xb - xa, yb - ya)
print('=== 2. 静默 3 秒后的漂移 = %.3f m  motion=%s ===' % (drift, mb))
print('判定:', '通过（失联后不再移动）' if drift < 0.06 else '失败！狗还在走')
PY
curl -s -X POST -d '{}' http://127.0.0.1:8766/api/vel/stop
echo