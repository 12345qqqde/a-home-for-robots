#!/bin/bash
source /tmp/dog_env.sh
SVC=/system/power_saving/enable
for f in enable enabled power_saving on off value flag open switch state mode set \
         power_saving_enable enable_power_saving enable_flag is_enable need_close \
         power_saving_mode saver save saving suspend sleep wake; do
  out=$(timeout 10 aorta service call $SVC "{\"$f\":false}" 2>&1)
  if echo "$out" | grep -q "unknown field"; then
    : # 不对，跳过
  else
    echo "  ★ $f  →  $(echo "$out" | grep -oP 'status:/s*/K/S+' | head -1) $(echo "$out" | grep -oP 'message:/s*"/K[^"]+' | head -1)"
  fi
done
echo "--- 试完 ---"
