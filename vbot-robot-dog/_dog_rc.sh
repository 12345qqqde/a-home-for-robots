#!/bin/bash
source /tmp/dog_env.sh
echo "=== runtime_control schema ==="
timeout 20 aorta schema get aorta/default/sys/schema_by_key/srv/locomotion/runtime_control 2>&1 | head -40
echo "=== set_run_mode schema ==="
timeout 20 aorta schema get aorta/default/sys/schema_by_key/srv/locomotion/set_run_mode 2>&1 | head -30
