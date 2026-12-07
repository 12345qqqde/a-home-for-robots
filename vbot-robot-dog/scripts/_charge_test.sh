#!/bin/bash
# 充电态下逐项测：哪些动作被充电闸拦，哪些可行
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
echo "=== 1 抬头 head_action pitch=0.5 ==="
timeout 12 aorta service call /locomotion/head_action '{"target_state":1,"mode":0,"req_id":"chg_head","pre_check":false,"action_path":"","duration_ms":2000,"loop_enabled":false,"playback_rate":1.0,"target_angles":[0.5,0.0]}' 2>&1 | tail -4
echo "=== 2 表情 高五 mode=51 ==="
timeout 12 aorta service call /display_node/play_emotion '{"target_state":1,"req_id":"chg_emo","pre_check":false,"mode":51,"duration_ms":-1}' 2>&1 | tail -4
echo "=== 3 说话 set_speak ==="
timeout 12 aorta service call /speech/set_speak '{"target_state":1,"mode":1,"req_id":"chg_say","pre_check":false,"human_language_text":"我在充电，身体动不了，但能抬头说话"}' 2>&1 | tail -4
echo "=== 4 握手 paw（预期被充电闸拦）==="
cat > /tmp/_paw2.json <<'EOF'
{"source":"robot_dog","input_type":"DagPresetRef","input":{"relative_path":"actions/SHAKEHAND_L.json"}}
EOF
timeout 25 aorta action send --json @/tmp/_paw2.json /rcp/execute_task 2>&1 | grep -E 'Status:|error|charging|task_name' | head -6
echo "=== 5 充电/电量状态 ==="
timeout 8 aorta topic echo /system/power_status --count 1 2>&1 | tail -15
