#!/bin/bash
. /userdata/vbot/robot_dog/env.sh
echo "=== services ==="
for s in lidar perception spatial_service locomotion; do
  printf "%-18s %s\n" "$s" "$(systemctl is-active $s.service 2>&1)"
done
echo "=== topic publishers ==="
for t in /lidar_points /odometry /servo/status /perception/detections2d; do
  echo "--- $t"
  timeout 10 aorta topic info "$t" 2>&1 | head -6
done
echo "=== health now ==="
timeout 10 curl -s http://127.0.0.1:8766/api/health | python3 -c "
import json,sys
h=json.load(sys.stdin)
print('uptime',h['uptime_s'],'children',h['children'],'sys_threads',h['system_threads'])
for k,v in h['streams'].items():
    print('  %-11s msgs=%-6s restarts=%-3s age=%-6s alive=%s' % (k,v['msgs'],v['restarts'],v['age_s'],v['alive']))
print('errors',h['errors'])
"
echo "=== brief content ==="
timeout 10 curl -s http://127.0.0.1:8766/api/brief | python3 -c "
import json,sys
b=json.load(sys.stdin)
print('keys',sorted(b.keys()))
print('pose',b.get('pose'))
print('lidar_n',len(b.get('lidar') or []))
print('loco',b.get('locomotion'))
print('bms',b.get('bms'))
"
