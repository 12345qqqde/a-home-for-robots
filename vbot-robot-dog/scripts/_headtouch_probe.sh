#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:$PATH
A=/opt/vita/aorta/bin/aorta
echo "=== head_touch 话题是否存在 ==="
$A topic list 2>/dev/null | grep -iE 'head_touch|touch|uwb' | head -5
echo "=== echo /uwb/head_touch 3条(摸头计数) ==="
timeout 8 $A topic echo /uwb/head_touch --count 3 2>/dev/null | grep -iE 'total_count|since_boot|count' | head -8
echo "=== HeadTouchEvent 服务/话题类型 ==="
$A topic info /uwb/head_touch 2>/dev/null | head -8
