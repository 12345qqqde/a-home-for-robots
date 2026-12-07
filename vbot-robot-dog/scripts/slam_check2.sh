#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== status ==="
timeout 8 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|map_status|context|num_keyframes|mileage' | head -6
echo "=== grid_map hz (12s) ==="
timeout 12 aorta topic hz /grid_map/compressed 2>&1 | tail -3
echo "=== query_map fov ==="
aorta service call /slam/query_map '{"max_points":200000,"hor_fov":180,"ver_fov":90}' -t 20 2>&1 | grep -E 'status:|success:|message:|frame_id|point_count' | head -8