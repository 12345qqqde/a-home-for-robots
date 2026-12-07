#!/bin/bash
echo "=== 全进程数 ==="
ps -e | wc -l
echo "=== 全部进程名（去重排序）==="
ps -eo comm --no-headers | sort -u | tr '\n' ' '
echo
echo
echo "=== 含 sensor/lidar/livox/mid/lio 的进程 ==="
ps -eo pid,user,pcpu,comm --no-headers | grep -iE "sensor|lidar|livox|mid360|lio|point|percep" | head -20
echo
echo "=== 开机时长 ==="
uptime
