import json, math, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
d = json.loads(op.open('http://127.0.0.1:8766/api/state', timeout=15).read())
cl = d.get('lidar') or []
p = d.get('pose') or {}
print(f"位姿 x={p.get('x')} y={p.get('y')} yaw={p.get('yaw')}")
print(f"点云 {len(cl)} 点\n")
# 8 扇区（机器人坐标系，x 前 y 左）
names = ['正前','左前','左','左后','正后','右后','右','右前']
clear = {}
for i, nm in enumerate(names):
    a0 = -math.pi/8 + i*math.pi/4
    a1 = a0 + math.pi/4
    ds = []
    for x, y, z, dist in cl:
        if z < -0.15 or z > 0.6:      # 只看机身高度范围
            continue
        ang = math.atan2(y, x)
        if a0 <= ang < a1:
            ds.append(dist)
    clear[nm] = min(ds) if ds else None
print(f"{'扇区':<6}{'最近距离':>10}   判定")
for nm in names:
    v = clear[nm]
    if v is None:
        print(f"{nm:<6}{'无回波':>10}   未知")
    else:
        verdict = '危险' if v < 0.45 else ('谨慎' if v < 0.8 else '可通行')
        print(f"{nm:<6}{v:>10.2f}   {verdict}")
