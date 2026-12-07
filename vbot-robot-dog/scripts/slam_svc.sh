#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
for s in /slam/set_slam_mode /slam/query_map /slam/get_path_to_target; do
  echo "=== $s ==="
  aorta service info $s 2>&1 | head -28
  echo ""
done