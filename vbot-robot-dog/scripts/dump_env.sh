#!/bin/bash
echo "=== env.sh ==="
cat /userdata/vbot/robot_dog/env.sh 2>/dev/null
echo "=== dog_node full env (filtered) ==="
PID=$(pgrep -f 'dog_node.py' | head -1)
tr '\0' '\n' < /proc/$PID/environ | grep -E 'ROS|FAST|DDS|RMW|CYCLONE|ZENOH|DOMAIN|LOCALHOST|DISCOVERY' | sort
