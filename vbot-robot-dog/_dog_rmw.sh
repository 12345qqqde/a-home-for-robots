#!/bin/bash
echo "=== 有哪些 RMW 实现 ==="
ls /opt/vita/aorta/ros/ | grep -i rmw
ls /opt/vita/ros/humble/lib/ 2>/dev/null | grep -i rmw | head
echo "=== watchdog 脚本（可读?）==="
cat /app/service/start_rmw_zenohd_watchdog.sh 2>&1 | head -25
echo "=== 桥接节点的 RMW 环境 ==="
tr '\0' '\n' < /proc/5935/environ 2>/dev/null | grep -iE "RMW|ZENOH" | head -6
