#!/bin/bash
echo "=== procs ==="; pgrep -af 'dog_collector.py|grid_map_du[m]per' | head -5
echo "=== dumper log ==="; tail -8 /tmp/grid_map_dumper.log 2>/dev/null
echo "=== files ==="; ls -l /tmp/grid_map.* 2>/dev/null
echo "=== collector http ==="; curl -s -m 5 http://127.0.0.1:8766/api/mapmeta; echo
echo "=== mode ==="; source /tmp/dog_env.sh 2>/dev/null; timeout 12 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|context|num_keyframes' | head -4