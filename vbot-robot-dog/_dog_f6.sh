#!/bin/bash
source /tmp/dog_env.sh
echo "=== 当前姿态 ==="
timeout 10 aorta topic echo /locomotion/status --count 1 2>&1 | grep -E "posture|motion|current_action"
echo "=== 试 mode 0..5，每次查姿态 ==="
for m in 0 1 2 3 4 5; do
  r=$(timeout 10 aorta service call /locomotion/set_run_mode "{\"mode\":$m}" 2>&1)
  st=$(echo "$r" | grep -oP 'status:/s*/K/S+' | head -1)
  msg=$(echo "$r" | grep -oP 'message:/s*"/K[^"]+' | head -1)
  sleep 3
  po=$(timeout 8 aorta topic echo /locomotion/status --count 1 2>&1 | grep -oP 'posture:/s*/K/S+' | head -1)
  ac=$(timeout 8 aorta topic echo /locomotion/status --count 1 2>&1 | grep -oP 'current_action:/s*"/K[^"]+' | head -1)
  echo "  mode=$m → $st $msg | 姿态=$po 动作=$ac"
done
