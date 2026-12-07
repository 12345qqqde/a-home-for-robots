#!/bin/bash
echo "=== 搜 fbs 定义 ==="
grep -rl "PowerSavingEnableRequest" /opt/vita /app 2>/dev/null | head -5
echo "--- RuntimeControlRequest ---"
grep -rl "RuntimeControlRequest" /opt/vita /app 2>/dev/null | head -5
echo "--- ControlEnableRequest ---"
grep -rl "ControlEnableRequest" /opt/vita /app 2>/dev/null | head -5
echo
echo "=== 内容 ==="
for f in $(grep -rl "PowerSavingEnableRequest\|RuntimeControlRequest\|ControlEnableRequest" /opt/vita /app 2>/dev/null | head -3); do
  echo "##### $f"
  grep -A8 "table PowerSavingEnableRequest\|table RuntimeControlRequest\|table ControlEnableRequest" "$f" 2>/dev/null | head -40
done
