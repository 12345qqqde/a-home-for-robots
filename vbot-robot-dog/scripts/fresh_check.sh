#!/bin/bash
# 唤醒 + 检查数据新鲜度（雷达是否真的在流）
D=/userdata/vbot/robot_dog
. "$D/env.sh"
echo "=== wake ==="
timeout 12 aorta service call /system/power_saving/enable '{}' -t 8 2>&1 | grep -E 'status|message' | head -3
timeout 12 aorta service call /locomotion/control_enable '{"enable":true}' -t 8 2>&1 | grep -E 'status|message' | head -3
timeout 12 aorta service call /locomotion/set_run_mode '{"mode":0}' -t 8 2>&1 | grep -E 'status|message' | head -3
sleep 14
echo "=== health ==="
timeout 10 curl -s http://127.0.0.1:8766/api/health > /tmp/_h.json
python3 - <<'PY'
import json
h = json.load(open('/tmp/_h.json'))
print('uptime', h['uptime_s'], 'children', h['children'], 'threads', h['system_threads'])
for k, v in h['streams'].items():
    print('  %-11s msgs=%-7s restarts=%-3s age=%-8s alive=%-5s src=%s' % (
        k, v['msgs'], v['restarts'], v['age_s'], v['alive'], v.get('src')))
print('errors', h['errors'])
PY
echo "=== brief x3 (间隔2s，看 age 是否一直在 0.2 左右) ==="
for i in 1 2 3; do
  timeout 8 curl -s http://127.0.0.1:8766/api/brief > /tmp/_b.json
  python3 - <<'PY'
import json
b = json.load(open('/tmp/_b.json'))
p = b.get('pose') or {}
print('lidar_n=%-4s age=%s pose=(%.3f, %.3f, yaw=%.3f) posture=%s' % (
    len(b.get('lidar') or []), b.get('age_s'),
    p.get('x', 0), p.get('y', 0), p.get('yaw', 0),
    (b.get('locomotion') or {}).get('posture')))
PY
  sleep 2
done
echo "=== lidar topic 直测 ==="
timeout 8 aorta topic hz /lidar_points 2>&1 | tail -3