#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "--- set_slam_mode {} ---"
timeout 10 aorta service call /slam/set_slam_mode '{}' -t 5 2>&1 | head -6
echo "--- set_slam_mode mode=1 ---"
timeout 10 aorta service call /slam/set_slam_mode '{"mode":1}' -t 5 2>&1 | head -6
echo "--- query_map {} ---"
timeout 10 aorta service call /slam/query_map '{}' -t 5 2>&1 | head -8