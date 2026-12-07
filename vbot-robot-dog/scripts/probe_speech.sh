#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
for rt in 1 2 3 4; do
  echo "--- request_type=$rt"
  aorta service call /speech_control "{\"request_type\":$rt}" -t 5 2>&1 | tail -14
done
