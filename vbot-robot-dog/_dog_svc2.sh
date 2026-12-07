#!/bin/bash
echo "=== systemd 里和 vbot/aorta/http 相关的服务 ==="
systemctl list-units --type=service --all --no-pager 2>/dev/null | grep -iE "vbot|aorta|vita|http|gate|api" | head -15
echo "=== 有没有 5000 相关配置 ==="
grep -rl "5000" /opt/vita/ 2>/dev/null | head -5
echo "=== 昨天可能跑的网关进程（现在没有）==="
ps -eo comm --no-headers | sort -u | grep -iE "http|gate|api|server|flask|uvicorn|gunicorn" | head
