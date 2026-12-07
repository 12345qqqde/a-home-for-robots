#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
echo "=== service info emo ==="
aorta service info /display_node/play_emotion 2>&1 | head -40
echo "=== service info set_speak ==="
aorta service info /speech/set_speak 2>&1 | head -30