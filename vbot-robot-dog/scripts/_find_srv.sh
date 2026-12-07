#!/bin/bash
echo "=== 找 srv 定义 ==="
find / -name "*.srv" -path "*power*" 2>/dev/null | head -5
echo "--- PowerSaving ---"
for f in $(find / -name "*.srv" 2>/dev/null | grep -iE "power|saving|wake|sleep" | head -8); do
  echo "### $f"; cat "$f"; echo
done
echo "=== 找 lowlevel_action srv ==="
for f in $(find / -name "*.srv" 2>/dev/null | grep -iE "lowlevel|runtime_control|control_enable|set_run_mode" | head -6); do
  echo "### $f"; cat "$f"; echo
done
