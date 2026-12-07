#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
for m in 2 3 4 0; do
  echo "=== set mode $m ==="
  aorta service call /slam/set_slam_mode "{\"mode\":$m}" -t 6 2>&1 | grep -E 'status:|accepted:|message:' | head -4
  sleep 2
  timeout 8 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|map_status|context|num_keyframes' | head -5
done
echo "=== query_map 200k ==="
aorta service call /slam/query_map '{"max_points":200000}' -t 15 2>&1 | grep -E 'status:|success:|error_code|message:|frame_id|point_count' | head -8