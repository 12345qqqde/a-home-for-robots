#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
pkill -f 'python3 /tmp/dog_voice.py' 2>/dev/null; sleep 1
cd /tmp && nohup setsid python3 /tmp/dog_voice.py 8767 >/tmp/dog_voice.log 2>&1 &
sleep 3
curl -s -m 5 http://127.0.0.1:8767/api/health; echo
echo "=== emo test ==="
curl -s -m 15 -X POST http://127.0.0.1:8767/api/chat -H "Content-Type: application/json" --data-binary @/tmp/_q_emo.json; echo