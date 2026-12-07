#!/bin/bash
echo "=== /app 顶层 ==="
ls /app 2>/dev/null
echo
echo "=== 可能的启动脚本 ==="
ls /app/*.sh /app/script/*.sh /app/bin/*.sh 2>/dev/null | head -20
echo
echo "=== lidar 相关可执行 ==="
ls /app/bin 2>/dev/null | head -40
echo
echo "=== 搜 lidar/slam 可执行 ==="
find /app -maxdepth 2 -type f -perm -u+x 2>/dev/null | grep -iE "lidar|slam|lio|mapping" | head -10
