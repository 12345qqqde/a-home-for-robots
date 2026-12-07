#!/bin/bash
# 充电状态连续采样 + 尝试软件断充（只读优先，写操作仅试官方服务）
A=/opt/vita/aorta/bin/aorta
echo "=== BMS 连续 5 次 ==="
for i in 1 2 3 4 5; do
  $A topic echo /bms_state --once 2>/dev/null | tr -d '\n' | head -c 400
  echo ""
  sleep 1
done
echo ""
echo "=== 有没有充电相关服务 ==="
$A service list 2>/dev/null | grep -iE 'charg|power|dock|bms' | head -20
echo ""
echo "=== 当前 auto 状态 ==="
curl -s --max-time 5 http://127.0.0.1:8766/api/auto | head -c 700
echo ""