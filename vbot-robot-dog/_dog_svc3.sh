#!/bin/bash
echo "=== 全部 VITA/aorta 服务 ==="
systemctl list-units --type=service --all --no-pager 2>/dev/null | grep -iE "vita|aorta|edu" | awk '{print $1, $4, $5}' | head -50
echo "=== 谁在听 5000 / HTTP ==="
ss -ltnp 2>/dev/null | grep -E ":5000|:80 |:8000|:8080" | head -5
echo "=== 网关类服务（按名字猜）==="
systemctl list-unit-files --no-pager 2>/dev/null | grep -iE "gate|http|api|web|server" | head -12
