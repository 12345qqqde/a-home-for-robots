#!/bin/bash
source /tmp/dog_env.sh
call() {
  echo "=== $1  请求=$2 ==="
  timeout 20 aorta service call "$1" "$2" 2>&1 | tail -12
  echo
}
call /locomotion/set_run_mode '{}'
call /locomotion/control_enable '{}'
call /sm/action/lowlevel '{}'
