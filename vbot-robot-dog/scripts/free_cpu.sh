#!/bin/bash
echo "=== top thread owners ==="
ps -eLf 2>/dev/null | awk 'NR>1{print $2}' | sort | uniq -c | sort -rn | head -6 | while read n pid; do
  echo "$n threads  $(ps -p $pid -o comm= 2>/dev/null)  pid=$pid"
done
echo "=== kill vln_exec ==="
for p in $(pgrep -f 'vln_exec'); do echo "kill $p"; kill -TERM $p 2>/dev/null; done
sleep 3
echo "=== after kill ==="
ps -eLf 2>/dev/null | wc -l
uptime
echo "=== retry set mode 2 ==="
source /tmp/dog_env.sh 2>/dev/null
aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | grep -E 'status:|message:' | head -4