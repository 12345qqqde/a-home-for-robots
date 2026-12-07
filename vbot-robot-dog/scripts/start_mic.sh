#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
ls -la /tmp/dog_mic_stream.py
pkill -f dog_mic_stream.py 2>/dev/null
sleep 1
nohup setsid bash -c 'while true; do python3 /tmp/dog_mic_stream.py 8768; sleep 2; done' >/tmp/dog_mic_stream.log 2>&1 &
sleep 3
pgrep -af dog_mic_stream | head -2
tail -5 /tmp/dog_mic_stream.log 2>/dev/null
