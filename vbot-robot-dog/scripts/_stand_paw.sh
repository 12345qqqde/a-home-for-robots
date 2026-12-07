#!/bin/bash
# 拔充电器后：站起 → 实测左右抬爪握手
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
echo "=== 站起三步 ==="
timeout 12 aorta service call /system/power_saving/enable '{}' 2>&1 | tail -2
sleep 1
timeout 12 aorta service call /locomotion/control_enable '{"enable":true}' 2>&1 | tail -2
sleep 1
timeout 12 aorta service call /locomotion/set_run_mode '{"mode":0}' 2>&1 | tail -2
sleep 3
echo "=== 姿态 ==="
curl -s -m 6 http://127.0.0.1:8766/api/state | python3 -c "import sys,json;d=json.load(sys.stdin);print('posture',d.get('locomotion',{}).get('posture'))" 2>/dev/null
echo "=== 左爪握手 SHAKEHAND_L ==="
cat > /tmp/_pawL.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SHAKEHAND_L.json"}}
EOF
timeout 30 aorta action send --json @/tmp/_pawL.json /rcp/execute_task 2>&1 | grep -E 'Status:|error|task_name|Message:' | head -8
sleep 2
echo "=== 右爪握手 SHAKEHAND ==="
cat > /tmp/_pawR.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SHAKEHAND.json"}}
EOF
timeout 30 aorta action send --json @/tmp/_pawR.json /rcp/execute_task 2>&1 | grep -E 'Status:|error|task_name|Message:' | head -8
