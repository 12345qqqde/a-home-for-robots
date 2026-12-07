#!/usr/bin/env bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
pkill -f dog_mic_stream.py 2>/dev/null
pkill -f "while true; do python3 /tmp/dog_mic_stream.py" 2>/dev/null
sleep 0.5
setsid nohup bash -c 'while true; do python3 /tmp/dog_mic_stream.py 8768; sleep 2; done' > /tmp/dog_mic_stream.log 2>&1 < /dev/null &
sleep 4
echo "--- listen ---"
ss -ltn 2>/dev/null | grep 8768 || echo "no listener"
echo "--- log ---"
tail -4 /tmp/dog_mic_stream.log 2>/dev/null
