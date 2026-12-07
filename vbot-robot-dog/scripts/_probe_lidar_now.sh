#!/bin/bash
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
AORTA=/opt/vita/aorta/bin/aorta
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1

echo "===== 1) 雷达话题是否真的在发（8 秒内计条数）====="
timeout 9 $AORTA topic echo --count 3 /lidar_points 2>&1 | grep -acE 'stamp|frame_id|width' 
echo "--- 上面若为 0 表示雷达静默 ---"

echo
echo "===== 2) 当前 SM 状态 ====="
timeout 8 $AORTA service call /system/sm_status '{}' 2>&1 | tail -20

echo
echo "===== 3) dog_voice 最近 8 条对话 ====="
python3 - <<'PY'
import urllib.request, json
try:
    d = json.loads(urllib.request.urlopen('http://127.0.0.1:8767/api/log', timeout=8).read().decode())
    for e in d[-8:]:
        print(' ', e.get('t'), e.get('role'), e.get('text'))
except Exception as e:
    print('ERR', e)
PY

echo
echo "===== 4) 雷达驱动 / 节点是否在 ====="
ps -eo pid,etime,pcpu,cmd | grep -iE 'lidar|livox|mid360|hesai|ouster' | grep -v grep | head -10
echo "--- 空表示没有雷达驱动进程命名匹配 ---"

echo
echo "===== 5) ROS2 话题列表里 lidar 相关 ====="
timeout 12 $AORTA topic list 2>/dev/null | grep -i lidar | head
