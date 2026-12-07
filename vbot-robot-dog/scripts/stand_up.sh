#!/bin/bash
# 让狗站起来的可靠序列：长超时 + 重试 + 状态回读
D=/userdata/vbot/robot_dog
. "$D/env.sh"
call() { timeout 25 aorta service call "$1" "$2" -t 18 2>&1 | grep -E 'status:|message:|error_code:|Error' | head -4; }
for i in 1 2 3; do
  echo "--- 第 $i 轮 ---"
  echo "[power_saving]"; call /system/power_saving/enable '{}'
  sleep 2
  echo "[control_enable]"; call /locomotion/control_enable '{"enable":true}'
  sleep 3
  echo "[set_run_mode]"; call /locomotion/set_run_mode '{"mode":0}'
  sleep 8
  P=$(timeout 12 aorta topic echo /locomotion/status --count 1 2>/dev/null | grep -E 'posture|motion|current_action' | head -3)
  echo "$P"
  if echo "$P" | grep -q STANDING; then echo "STANDING OK"; break; fi
done
echo "=== sm_status ==="
timeout 12 aorta topic echo /system/sm_status --count 1 2>/dev/null | head -30
echo "=== bms ==="
timeout 12 aorta topic echo /bms_state --count 1 2>/dev/null | grep -E 'soc_percent|is_charger|charge_state|error|fault' | head -8
echo "=== 数据新鲜度 ==="
timeout 8 curl -s http://127.0.0.1:8766/api/brief > /tmp/_b.json
python3 - <<'PY'
import json
b = json.load(open('/tmp/_b.json'))
print('age', b.get('age_s'))
print('lidar_n', len(b.get('lidar') or []))
print('loco', b.get('locomotion'))
PY