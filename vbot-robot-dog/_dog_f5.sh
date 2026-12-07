#!/bin/bash
source /tmp/dog_env.sh
echo "=== set_run_mode {mode:STAND} ==="
timeout 12 aorta service call /locomotion/set_run_mode '{"mode":"STAND"}' 2>&1 | tail -10
echo
echo "=== set_run_mode {mode:0} ==="
timeout 12 aorta service call /locomotion/set_run_mode '{"mode":0}' 2>&1 | tail -8
echo
echo "=== runtime_control {command:STAND} ==="
timeout 12 aorta service call /locomotion/runtime_control '{"command":"STAND"}' 2>&1 | tail -10
