#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
aorta service call /slam/set_slam_mode '{"mode":1}' -t 6 > /tmp/r_mode1.txt 2>&1
echo "=== mode1 reply ==="; sed -n '1,40p' /tmp/r_mode1.txt
sleep 3
echo "=== slam status ==="
timeout 10 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|loc_status|odom_status|map_status|num_keyframes|context|current_map_name' | head -10
echo "=== grid_map hz ==="
timeout 9 aorta topic hz /grid_map/compressed 2>&1 | tail -4
echo "=== query_map reply ==="
aorta service call /slam/query_map '{}' -t 6 > /tmp/r_query.txt 2>&1
sed -n '1,50p' /tmp/r_query.txt