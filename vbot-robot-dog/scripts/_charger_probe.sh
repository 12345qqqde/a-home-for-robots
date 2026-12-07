#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== BMS 实时(多次) ==="
for i in 1 2 3; do
  curl -s -m 5 http://127.0.0.1:8766/api/state | python3 -c "import sys,json; d=json.load(sys.stdin); b=d.get('bms') or {}; print('charging',b.get('charging'),'charge_state',b.get('charge_state'),'current_ma',b.get('current_ma'),'soc',b.get('soc'))"
  sleep 1
done
echo "=== 电源/充电相关话题 ==="
$A topic list 2>/dev/null | grep -iE 'power|charg|bms|battery|adapter|plug' | head -10
echo "=== 电源相关服务 ==="
$A service list 2>/dev/null | grep -iE 'power|charg|battery' | head -10
echo "=== bms 原始话题 ==="
$A topic echo /bms/status --count 1 2>/dev/null | head -c 500
echo
$A topic echo /system/power_status --count 1 2>/dev/null | head -c 400
