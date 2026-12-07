#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
echo "=== SetRunMode.srv 定义 ==="
find /opt/vita/aorta -name 'SetRunMode.srv' 2>/dev/null | head -1 | xargs cat 2>/dev/null
echo "=== PowerSaving srv ==="
find /opt/vita/aorta -path '*power_saving*' -name '*.srv' 2>/dev/null | head -3 | while read f; do echo "--- $f"; cat "$f"; done
echo "=== 当前 run_mode / 姿态 ==="
curl -s -m 5 http://127.0.0.1:8766/api/state | python3 -c "import sys,json;d=json.load(sys.stdin);l=d.get('locomotion',{});print(json.dumps(l,ensure_ascii=False)[:400])" 2>/dev/null
