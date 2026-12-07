#!/bin/bash
source /tmp/dog_env.sh
SVC=/locomotion/control_enable
for f in enable enabled control_enable value flag open on switch state set \
         enable_control is_enable control flag_enable enable_flag; do
  out=$(timeout 10 aorta service call $SVC "{\"$f\":true}" 2>&1)
  if echo "$out" | grep -q "unknown field"; then
    echo "  $f : 字段名错"
  else
    st=$(echo "$out" | grep -oP 'status:/s*/K/S+' | head -1)
    msg=$(echo "$out" | grep -oP 'message:/s*"/K[^"]+' | head -1)
    err=$(echo "$out" | grep -oP 'error: \K.*' | head -1)
    echo "  ★ $f : status=$st msg=$msg ${err:0:60}"
  fi
done
