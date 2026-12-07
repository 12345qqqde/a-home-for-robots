import json, urllib.request
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
d = json.loads(op.open('http://192.168.43.7:8766/api/state', timeout=15).read())
print('pose      =', d.get('pose'))
print('雷达点数  =', len(d.get('lidar') or []), '| meta =', d.get('lidar_meta'))
print('相机 meta =', d.get('cam_meta'))
print('检测框    =', len(d.get('detections') or []))
print('错误      =', d.get('errors'))
for n in ('left', 'right'):
    try:
        b = op.open(f'http://192.168.43.7:8766/api/{n}.jpg', timeout=12).read()
        open(rf'D:/视觉抓取/_real_{n}.jpg', 'wb').write(b)
        print(f'{n}.jpg  {len(b)} 字节 → _real_{n}.jpg')
    except Exception as e:
        print(f'{n}.jpg  {type(e).__name__}')
