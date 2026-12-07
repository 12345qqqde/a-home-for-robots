#!/bin/bash
. /userdata/vbot/robot_dog/env.sh
echo "=== wake ==="
timeout 15 aorta service call /system/power_saving/enable '{}' -t 8 2>&1 | tail -3
sleep 2
timeout 15 aorta service call /locomotion/control_enable '{"enable":true}' -t 8 2>&1 | tail -3
sleep 2
timeout 15 aorta service call /locomotion/set_run_mode '{"mode":0}' -t 8 2>&1 | tail -3
echo "=== wait 20s for sensors ==="
sleep 20
for s in lidar perception spatial_service; do
  printf "%-18s %s\n" "$s" "$(systemctl is-active $s.service 2>&1)"
done
echo "=== health ==="
timeout 10 curl -s http://127.0.0.1:8766/api/health | python3 -c "
import json,sys
h=json.load(sys.stdin)
print('uptime',h['uptime_s'],'children',h['children'],'sys_threads',h['system_threads'])
for k,v in h['streams'].items():
    print('  %-11s msgs=%-6s restarts=%-3s age=%-6s' % (k,v['msgs'],v['restarts'],v['age_s']))
"
echo "=== brief ==="
timeout 10 curl -s http://127.0.0.1:8766/api/brief | python3 -c "
import json,sys
b=json.load(sys.stdin)
print('pose',b.get('pose'))
print('lidar_n',len(b.get('lidar') or []))
print('loco',b.get('locomotion'))
"
