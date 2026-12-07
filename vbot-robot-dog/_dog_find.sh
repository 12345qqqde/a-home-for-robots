#!/bin/bash
echo "=== 找 move_param.json ==="
find / -name "move_param.json" 2>/dev/null | head -5
echo "=== 找 atom 目录 ==="
find / -maxdepth 7 -type d -name "atom" 2>/dev/null | head -5
echo "=== 找 lie_param.json（已确认存在）==="
find / -name "lie_param.json" 2>/dev/null | head -3
