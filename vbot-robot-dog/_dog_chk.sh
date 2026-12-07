#!/bin/bash
source /tmp/dog_env.sh
echo "=== 1. vbot 能否绑端口 ==="
timeout 5 python3 -c "
import socket
s=socket.socket(); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
try:
    s.bind(('0.0.0.0',8766)); s.listen(1); print('  8766 可绑'); s.close()
except Exception as e: print('  失败', e)
"
echo "=== 2. python3 有哪些模块 ==="
python3 -c "
import importlib
for m in ('http.server','json','struct','numpy','PIL'):
    try: importlib.import_module(m); print('  OK', m)
    except Exception as e: print('  无', m)
"
echo "=== 3. lidar_points 完整结构（看有没有数据数组）==="
timeout 20 aorta topic echo /lidar_points --count 1 2>&1 | sed -n '1,12p;/data/,$p' | head -40
echo "=== 4. servo/status 一条 ==="
timeout 15 aorta topic echo /servo/status --count 1 2>&1 | head -20
