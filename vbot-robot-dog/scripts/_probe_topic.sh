#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH

echo "=== aorta topic --help ==="
aorta topic --help 2>&1 | head -30

echo
echo "=== aorta topic echo --help ==="
aorta topic echo --help 2>&1 | head -40

echo
echo "=== topic list 里的图像话题 ==="
aorta topic list 2>&1 | grep -i -E 'image|depth|h265|jpeg' | head -20
