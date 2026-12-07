#!/bin/bash
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
echo "=== 所有 h265 / image 话题 ==="
/opt/vita/aorta/bin/aorta topic list 2>/dev/null | grep -iE 'image|h265' | head -20
echo "=== aorta Python SDK ==="
python3 -c "import aorta; print('SDK_OK', [x for x in dir(aorta) if not x.startswith('_')][:20])" 2>&1 | head -3
echo "=== 右目 h265 频率 ==="
timeout 6 /opt/vita/aorta/bin/aorta topic hz /image_right_raw/h265 2>&1 | grep -E 'average rate' | head -3
echo "=== CPU 核数/负载 ==="
nproc; cat /proc/loadavg
