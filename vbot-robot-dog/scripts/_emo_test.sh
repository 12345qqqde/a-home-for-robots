#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
echo "=== SAY_HI(32) ==="
aorta service call /display_node/play_emotion '{"target_state":1,"req_id":"t1","pre_check":false,"mode":32,"duration_ms":-1}' 2>&1 | grep -E "status|message|error_code" | head -5
sleep 2
echo "=== HAPPY(20) ==="
aorta service call /display_node/play_emotion '{"target_state":1,"req_id":"t2","pre_check":false,"mode":20,"duration_ms":-1}' 2>&1 | grep -E "status|message|error_code" | head -5