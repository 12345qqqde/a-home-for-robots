#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== uptime ==="; uptime
echo "=== kill vln_exec ==="; pkill -f vln_exec && echo killed || echo none
sleep 2
echo "=== set mode 2 ==="
aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | grep -E 'status:|message:' | head -3
sleep 3
echo "=== status ==="
timeout 8 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|map_status|context|num_keyframes' | head -5
echo "=== restart collector ==="
pkill -f 'dog_collector\.py' ; sleep 1
cd /tmp && setsid nohup python3 /tmp/dog_collector.py </dev/null >>/tmp/dog_collector.log 2>&1 & disown
echo "=== start dumper ==="
pkill -f 'grid_map_du[m]per' ; sleep 1
cd /tmp && setsid nohup python3 /tmp/grid_map_dumper.py </dev/null >/tmp/grid_map_dumper.log 2>&1 & disown
sleep 14
echo "=== files ==="; ls -l /tmp/grid_map.png /tmp/grid_map.jpg 2>/dev/null; cat /tmp/grid_map.json 2>/dev/null
echo ""
echo "=== dumper log ==="; tail -5 /tmp/grid_map_dumper.log