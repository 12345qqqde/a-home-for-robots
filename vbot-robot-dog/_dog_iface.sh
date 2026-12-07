#!/bin/bash
source /opt/vita/ros/humble/setup.bash >/dev/null 2>&1
export ROS_DOMAIN_ID=178
echo "=== 能否 import ==="
python3 - <<'PY'
import importlib
for m in ('camera_msgs.srv','slam_msgs.srv','aorta_msgs.srv','function_msgs.srv','software_msgs.msg'):
    try:
        mod=importlib.import_module(m)
        print('  OK', m, [n for n in dir(mod) if n[0].isupper()][:12])
    except Exception as e:
        print('  FAIL', m, type(e).__name__, str(e)[:60])
PY
echo "=== 找包路径 ==="
find / -maxdepth 6 -type d -name "camera_msgs" 2>/dev/null | head -5
find / -maxdepth 6 -name "GetJpegImages.srv" 2>/dev/null | head -3
