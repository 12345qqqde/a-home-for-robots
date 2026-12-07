#!/bin/bash
echo "=== 全部 app 进程 ==="
ps aux --sort=-%cpu | head -22 | awk '{printf "%s %s%% %s ", $2, $3, $11; for(i=12;i<=14;i++) printf "%s ", $i; print ""}'
echo
echo "=== /opt/vita 下可执行 ==="
ls /opt/vita/aorta/bin 2>/dev/null | head -20
echo
echo "=== 与定位/雷达相关的进程 ==="
ps aux | grep -iE "ros2|aorta|lidar|slam|nav|mid360|livox" | grep -v grep | awk '{printf "%s %s%% ", $2, $3; for(i=11;i<=13;i++) printf "%s ", $i; print ""}' | head -20
