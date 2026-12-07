#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
echo "=== aorta service --help ==="
aorta service --help 2>&1 | head -30
echo "=== call play_emotion {} ==="
aorta service call /display_node/play_emotion '{}' 2>&1 | head -20
echo "=== schema dir ==="
ls /opt/vita/aorta/ 2>/dev/null | head
find / -name "PlayEmotion*" -o -name "*play_emotion*" 2>/dev/null | head -10