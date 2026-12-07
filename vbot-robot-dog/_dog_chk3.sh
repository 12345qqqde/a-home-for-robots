#!/bin/bash
source /tmp/dog_env.sh
for i in 1 2 3 4 5 6; do
  st=$(timeout 10 aorta topic echo /system/sm_status --count 1 2>&1 | grep -oP 'state_name:/s*"/K[^"]+' | head -1)
  po=$(timeout 10 aorta topic echo /locomotion/status --count 1 2>&1 | grep -oP 'posture:/s*/K/S+' | head -1)
  ac=$(timeout 10 aorta topic echo /locomotion/status --count 1 2>&1 | grep -oP 'current_action:/s*"/K[^"]+' | head -1)
  echo "  t=$((i*5))s  状态机=$st  姿态=$po  动作=$ac"
  sleep 5
done
