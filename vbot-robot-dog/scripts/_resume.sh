#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

show() {
  echo "--- $1"
  timeout 12 aorta service call "$1" "$2" 2>&1 | grep -vE "Calling service|^\}|aorta_header|publish_stamp_ns|publisher_node|sequence|Service reply" | head -8
}

echo "=== runtime_control 空参试 ==="
show /locomotion/runtime_control '{}'
echo "=== runtime_control resume ==="
show /locomotion/runtime_control '{"enable":true}'
echo "=== runtime_control action=resume ==="
show /locomotion/runtime_control '{"action":"resume"}'
echo
echo "=== 系统状态机 ==="
timeout 6 aorta topic echo -c 1 /locomotion/status 2>&1 | head -30
