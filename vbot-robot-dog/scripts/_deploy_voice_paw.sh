#!/bin/bash
# 部署 dog_voice 并重启，然后测 paw
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
pkill -f dog_voice.py 2>/dev/null
sleep 1
cd /tmp
nohup python3 /tmp/dog_voice.py > /tmp/dog_voice.log 2>&1 &
sleep 3
echo "=== health ==="
curl -s -m 6 http://127.0.0.1:8767/api/health
echo
echo "=== paw left ==="
curl -s -m 25 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"paw","value":"left"}'
echo
echo "=== paw right ==="
curl -s -m 25 -X POST http://127.0.0.1:8767/api/act -H 'Content-Type: application/json' -d '{"action":"paw","value":"right"}'
echo
echo "=== person ==="
curl -s -m 25 http://127.0.0.1:8767/api/person
echo
