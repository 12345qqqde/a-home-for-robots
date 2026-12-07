#!/bin/bash
echo "=== collector state (short) ==="
curl -s -m 8 http://127.0.0.1:8766/api/state | python3 -c "
import json,sys
d=json.load(sys.stdin)
print('errors=',d.get('errors'))
print('pose=',d.get('pose'))
print('lidar_pts=',len(d.get('lidar') or []),'bms=',{k:(d.get('bms') or {}).get(k) for k in ('soc','soc_percent','charge_state','is_charger_connected')})
print('cam_left_bytes=',len(d.get('cam_left') or []))
" 2>&1 | head -6
echo "=== left.jpg ==="
curl -s -m 8 -o /tmp/l.jpg -w "http=%{http_code} bytes=%{size_download}\n" http://127.0.0.1:8766/api/left.jpg