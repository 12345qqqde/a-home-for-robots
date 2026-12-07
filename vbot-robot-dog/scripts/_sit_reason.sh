#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
printf '%s' '{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SITUP.json"}}' > /tmp/_sit.json
OUT=$($A action send --non-blocking --json @/tmp/_sit.json /rcp/execute_task 2>&1)
GID=$(echo "$OUT" | grep -oE 'goal-id [0-9a-f-]+' | head -1 | cut -d' ' -f2)
GSEC=$(echo "$OUT" | grep -oE 'goal-secret [0-9a-f]+' | head -1 | cut -d' ' -f2)
echo "=== SITUP wait 完整错误 ==="
$A action wait --goal-id "$GID" --goal-secret "$GSEC" --timeout 12 /rcp/execute_task 2>&1 | grep -iE 'message|error_category|Status|charger|posture' | head -8
echo "=== 充电状态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); b=d.get('bms') or {}; print('charging',b.get('charging'),'soc',b.get('soc'))"
