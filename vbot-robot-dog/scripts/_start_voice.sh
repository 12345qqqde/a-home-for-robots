#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
sed -i 's/\r$//' /tmp/dog_voice.py
pkill -f dog_voice.py
sleep 1
nohup python3 /tmp/dog_voice.py > /tmp/dog_voice.log 2>&1 &
sleep 3
echo "HEALTH: $(curl -s -m 8 http://127.0.0.1:8767/api/health)"
echo "HEAD_UP: $(curl -s -m 25 -X POST http://127.0.0.1:8767/api/head -H 'Content-Type: application/json' -d '{"pitch":0.6,"yaw":0}')"
sleep 3
echo "HEAD_DOWN: $(curl -s -m 25 -X POST http://127.0.0.1:8767/api/head -H 'Content-Type: application/json' -d '{"pitch":-0.4,"yaw":0}')"
sleep 3
echo "HEAD_LEVEL: $(curl -s -m 25 -X POST http://127.0.0.1:8767/api/head -H 'Content-Type: application/json' -d '{"pitch":0.0,"yaw":0}')"
echo "EMO_HI: $(curl -s -m 25 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"emo","value":"打招呼"}')"
