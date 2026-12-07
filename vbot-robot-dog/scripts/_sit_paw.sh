#!/bin/bash
# 坐下→抬爪 序列实测（客户端逐预设等终态）
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
P=$(curl -s -m 5 http://127.0.0.1:8766/api/state | python3 -c "import sys,json;print(json.load(sys.stdin).get('locomotion',{}).get('posture',''))" 2>/dev/null)
echo "当前姿态=$P"
cat > /tmp/_sit.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SITUP.json"}}
EOF
echo "=== 1) 坐下 SITUP（阻塞等终态）==="
timeout 40 aorta action send --json @/tmp/_sit.json /rcp/execute_task 2>&1 | grep -E 'Status:|error_category_str|"error"|task_name' | head -8
echo "坐后姿态:"
curl -s -m 5 http://127.0.0.1:8766/api/state | python3 -c "import sys,json;print(json.load(sys.stdin).get('locomotion',{}).get('posture',''))" 2>/dev/null
sleep 2
echo "=== 2) 左爪握手 SHAKEHAND_L（阻塞等终态）==="
timeout 40 aorta action send --json @/tmp/_pawL.json /rcp/execute_task 2>&1 | grep -E 'Status:|error_category_str|"error"|task_name' | head -8
