#!/bin/bash
echo "===== 狗上 python 进程 ====="
ps aux | grep -E "python3|dog_voice|dog_push|dog_h265" | grep -v grep | head -20
echo
echo "===== /tmp 下日志尾部 ====="
for f in /tmp/dog_voice.log /tmp/dog_h265.log /tmp/dog_push.log /tmp/voice_*.log; do
  [ -f "$f" ] && { echo "--- $f"; tail -n 12 "$f"; }
done
echo
echo "===== 姿态 ====="
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|motion:|current_action:"
