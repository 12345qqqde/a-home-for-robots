#!/bin/bash
source /tmp/dog_env.sh
probe() {
  local svc="$1"; shift
  echo "=== $svc ==="
  for f in "$@"; do
    out=$(timeout 8 aorta service call "$svc" "{\"$f\":\"STAND\"}" 2>&1)
    if echo "$out" | grep -q "unknown field"; then
      echo "  $f : 字段名错"
    else
      echo "  ★ $f : $(echo "$out" | grep -oP 'status:/s*/K/S+' | head -1) | $(echo "$out" | grep -oP 'message:/s*"/K[^"]+' | head -1) | $(echo "$out" | grep -oP 'error:/s*/K.{0,70}' | head -1)"
    fi
  done
}
probe /locomotion/set_run_mode mode run_mode value name target type state cmd command action
probe /locomotion/runtime_control mode run_mode value command cmd action pose posture state target type
