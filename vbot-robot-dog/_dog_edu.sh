#!/bin/bash
echo "=== /opt/vita/aorta 可读部分 ==="
ls -la /opt/vita/aorta/ 2>&1 | head -12
echo "=== aorta CLI? ==="
ls /opt/vita/aorta/bin 2>&1 | head -10
which aorta 2>/dev/null
echo "=== edu 白名单在哪 ==="
find /opt/vita /app /run -maxdepth 4 -name "edu_directory.json" 2>/dev/null | head -3
ls -la /app/zenoh/ 2>&1 | head -6
echo "=== 桥接节点启动参数（完整）==="
tr '\0' ' ' < /proc/5935/cmdline 2>/dev/null | cut -c1-400
echo
echo "=== 桥接节点环境里的关键变量 ==="
tr '\0' '\n' < /proc/5935/environ 2>/dev/null | grep -iE "AORTA|ZENOH|EDU|ALLOW" | head -8
