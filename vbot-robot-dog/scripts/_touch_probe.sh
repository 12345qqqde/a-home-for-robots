#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "=== /uwb/head_touch 10 条 ==="
timeout 15 aorta topic echo -c 10 /uwb/head_touch 2>&1 | head -60

echo
echo "=== servo head 误差快照 x5 ==="
for i in 1 2 3 4 5; do
  timeout 6 aorta topic echo -c 1 /lowlevel/servo_status 2>&1 | tr -d '\n' | \
    grep -oE 'head_(pitch|yaw)"[^}]*' | head -4
  echo "---"
  sleep 0.6
done

echo "=== 姿态/运动 ==="
timeout 8 aorta topic echo -c 1 /locomotion/status 2>&1 | grep -E "posture:|motion:|current_action:"
