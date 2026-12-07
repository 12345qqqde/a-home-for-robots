#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

for k in srv/system/power_saving/enable srv/locomotion/runtime_control \
         srv/locomotion/control_enable srv/locomotion/set_run_mode; do
  echo "========== $k"
  timeout 8 aorta schema get --key "aorta/default/sys/schema_by_key/$k" 2>&1 | head -40
  echo
done
