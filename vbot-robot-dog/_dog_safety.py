import json, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
d = json.loads(op.open('http://127.0.0.1:8766/api/state', timeout=15).read())
print('=== 隧道通了 ===')
print('pose =', d.get('pose'))
print('雷达 =', len(d.get('lidar') or []), '点')
# 最近障碍距离
cl = d.get('lidar') or []
if cl:
    import math
    near = sorted(cl, key=lambda p: p[3])[:5]
    print('最近 5 个点距离:', [round(p[3], 2) for p in near])
    front = [p for p in cl if p[0] > 0.1 and abs(p[1]) < 0.35]
    print('前方扇区点数:', len(front), '| 最近前方距离:',
          round(min(p[3] for p in front), 2) if front else '无')
print()
print('=== 状态机 /sm/status ===')
print((d.get('sm') or {}).get('raw', '—')[:700])
print()
print('=== 运动状态 /locomotion/status ===')
print((d.get('locomotion') or {}).get('raw', '—')[:700])
