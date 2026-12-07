#!/bin/bash
# volume_probe2.sh —— aorta CLI 直调 /volume_control（脚本文件避免转义地狱）
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp

for app in tts chat machine_language machine system safety voice audio default; do
  echo "--- app=$app ---"
  timeout 12 aorta service call /volume_control \
    "{\"app_name\":\"$app\",\"volume\":50}" 2>&1 | grep -v '^Calling\|WARN' | tail -6
done
