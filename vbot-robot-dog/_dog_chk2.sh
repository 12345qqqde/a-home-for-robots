#!/bin/bash
echo "=== 8766 监听状态 ==="
ss -ltn 2>/dev/null | grep 8766 || echo "  未监听"
echo "=== 本机自测 ==="
timeout 12 python3 - <<'PY'
import json, urllib.request
try:
    d = json.loads(urllib.request.urlopen('http://127.0.0.1:8766/api/state', timeout=10).read())
    print('  pose =', d.get('pose'))
    print('  雷达点数 =', len(d.get('lidar') or []))
    print('  相机 =', d.get('cam_meta'))
    print('  错误 =', d.get('errors'))
except Exception as e:
    print('  失败', type(e).__name__, str(e)[:80])
PY
echo "=== 防火墙 ==="
sudo -n iptables -L -n 2>/dev/null | head -5 || echo "  无权限查 iptables"
