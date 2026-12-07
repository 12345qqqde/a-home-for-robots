#!/bin/bash
echo "===== 搜 fbs2ros 生成的 power saving srv"
grep -rl "PowerSavingEnableRequest" /opt/vita/aorta/ros 2>/dev/null | head -10
echo
for f in $(grep -rl "PowerSavingEnableRequest" /opt/vita/aorta/ros 2>/dev/null | grep -E "\.srv$|\.msg$|\.idl$" | head -4); do
  echo "##### $f"
  sed -n '1,60p' "$f"
  echo
done
