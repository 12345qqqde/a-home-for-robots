#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

sm() {
  timeout 6 aorta topic echo -c 1 /system/state_machine/status 2>&1 | grep -iE "state_name|in_power_saving" | head -3
}
echo "=== 当前 SM ==="
sm

echo "=== 再发一次关省电 {} ==="
timeout 20 aorta service call /system/power_saving/enable '{}' 2>&1 | grep -E "status:|message:" | head -3
for i in 1 2 3 4 5 6; do
  sleep 4
  echo "-- +$((i*4))s"
  sm
done
