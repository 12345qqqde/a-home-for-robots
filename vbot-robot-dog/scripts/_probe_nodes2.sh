#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== nodes list ==="
timeout 10 aorta nodes list 2>&1 | head -40
echo
echo "=== topic list ==="
timeout 10 aorta topic list 2>&1 | head -50
