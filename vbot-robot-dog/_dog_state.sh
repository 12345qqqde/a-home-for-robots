#!/bin/bash
source /tmp/dog_env.sh
for t in /system/sm_status /sm/status /locomotion/status /locomotion/body_action_status; do
  echo "=== $t ==="
  timeout 12 aorta topic echo $t --count 1 2>&1 | tail -25
  echo
done
echo "=== 服务：充电/模式相关 ==="
timeout 12 aorta service list 2>&1 | grep -iE "charg|power|mode|enable|control" | head -10
