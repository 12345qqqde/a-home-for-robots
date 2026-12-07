#!/bin/bash
source /tmp/dog_env.sh
echo "=== env check ==="; echo "ZENOH=$ZENOH_SESSION_CONFIG_URI"; which aorta
echo "=== set mode 2 ==="
aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | grep -E 'status:|accepted:|message:' | head -4
sleep 3
echo "=== status ==="
timeout 10 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|context|num_keyframes' | head -4
echo "=== collector state errors ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import json,sys; d=json.load(sys.stdin); print('errors=',d.get('errors'),'pose=',d.get('pose',{}).get('x'),d.get('pose',{}).get('y'),'lidar=',len(d.get('lidar') or []))" 2>&1 | head -3