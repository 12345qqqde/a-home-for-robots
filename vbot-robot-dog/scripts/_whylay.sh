#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "===== 当前状态机 ====="
timeout 8 aorta topic echo -c 1 /system/sm_status 2>&1 | grep -E "state_id|state_name|in_power_saving|message" | head -10
echo
echo "===== 姿态 ====="
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|motion:|current_action:|source:"
echo
echo "===== 最近动作报表（20 条）====="
timeout 12 aorta topic echo -c 20 /locomotion/action_report 2>&1 | grep -iE "action_name|status|error|reason|fail" | head -40
echo
echo "===== 低电/充电 ====="
timeout 8 aorta topic echo -c 1 /bms/status 2>&1 | grep -iE "soc|charging|current|voltage|state" | head -10
