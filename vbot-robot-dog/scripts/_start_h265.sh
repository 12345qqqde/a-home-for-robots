#!/bin/bash
# 起 h265 直采推流
pkill -f dog_push.py 2>/dev/null
pkill -f dog_h265_push.py 2>/dev/null
sleep 1

export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

LAPTOP_IP=${1:-192.168.43.4}
PORT=${2:-9110}
RES=${3:-q}
FPS=${4:-0}

nohup python3 /tmp/dog_h265_push.py "$LAPTOP_IP" "$PORT" "$RES" "$FPS" > /tmp/dog_h265_push.log 2>&1 &
sleep 5
echo "=== 进程 ==="
pgrep -af dog_h265_push.py | head -3
echo "=== 日志 ==="
cat /tmp/dog_h265_push.log | head -20
