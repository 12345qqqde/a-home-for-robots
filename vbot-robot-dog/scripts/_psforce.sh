#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

sm() {
  timeout 8 aorta topic echo -c 1 /system/sm_status 2>&1 | grep -iE "state_name|in_power_saving|state_id" | head -6
}

echo "=== 现在 ==="
sm
echo "=== 发 6 次关省电（间隔2s） ==="
for i in 1 2 3 4 5 6; do
  r=$(timeout 20 aorta service call /system/power_saving/enable '{}' 2>&1 | grep -E "status:|message:" | tr '\n' ' ')
  echo "  #$i $r"
  sleep 2
  sm | grep -i in_power || true
done
echo "=== 等 15s 后再看 ==="
sleep 15
sm
