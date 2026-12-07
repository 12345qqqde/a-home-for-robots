#!/bin/bash
pkill -f dog_push.py 2>/dev/null
sleep 2
echo "=== 推流已停，负载 ==="
cat /proc/loadavg
echo "=== 干净基线扫描 ==="
bash /tmp/_dogpy.sh /tmp/_cam_sweep.py
