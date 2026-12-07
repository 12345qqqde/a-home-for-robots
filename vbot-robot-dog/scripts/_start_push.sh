#!/bin/bash
# 启动狗端推流（绕开 SSH 隧道）
pkill -f dog_stream.py 2>/dev/null
pkill -f dog_push.py 2>/dev/null
sleep 1

export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH

LAPTOP_IP=${1:-192.168.43.4}
PORT=${2:-9110}
QUALITY=${3:-45}
WORKERS=${4:-6}

nohup python3 /tmp/dog_push.py "$LAPTOP_IP" "$PORT" "$QUALITY" "$WORKERS" > /tmp/dog_push.log 2>&1 &
sleep 4
echo "=== 进程 ==="
pgrep -af dog_push.py | head -3
echo "=== 日志 ==="
cat /tmp/dog_push.log 2>/dev/null | head -12
