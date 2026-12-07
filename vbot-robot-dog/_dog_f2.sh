#!/bin/bash
source /tmp/dog_env.sh
echo "=== 空请求 {} ==="
timeout 12 aorta service call /system/power_saving/enable '{}' 2>&1 | tail -10
echo
echo "=== control_enable 空请求（对照）==="
timeout 12 aorta service call /locomotion/control_enable '{}' 2>&1 | tail -8
echo
echo "=== 找 schema 里的字段名（strings 扫库）==="
for so in $(find /opt/vita -name "*.so*" 2>/dev/null | head -40); do
  r=$(strings "$so" 2>/dev/null | grep -iE "power_saving|PowerSaving" | head -3)
  [ -n "$r" ] && echo "$so: $r"
done | head -10
