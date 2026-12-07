#!/bin/bash
source /tmp/dog_env.sh
probe() {
  local path="$1"; local args="$2"; local label="$3"
  cat > /tmp/p.json <<JSON
{"source":"robot_dog","input_type":"DagPresetRef",
 "input":{"relative_path":"$path",
  "template_args":[{"name":"task_id","value_json":"\"probe_$RANDOM\""}$args]}}
JSON
  echo "=== $label ($path) ==="
  timeout 15 aorta action send --non-blocking --json @/tmp/p.json /rcp/execute_task 2>&1 | tail -8
  echo
}
probe "atom/sit_param.json" "" "坐下"
probe "atom/lie_param.json" "" "趴下"
probe "atom/stand_param.json" "" "站立"
