#!/bin/bash
export PATH=/opt/vita/aorta/bin:$PATH
export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
export RMW_IMPLEMENTATION=rmw_zenoh_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
echo "=== A) execute_task 服务 schema ==="
timeout 20 aorta schema get /rcp/execute_task --describe 2>&1 | head -60
echo "=== B) 设备上支持的动作/预设列举接口 ==="
timeout 15 aorta service list 2>&1 | grep -i -e action -e preset -e emotion -e rcp -e skill | head -20
echo "=== C) 不带 -xdev 全盘找 SHAKEHAND ==="
timeout 60 find / -iname '*SHAKEHAND*' 2>/dev/null | head -10
echo "=== D) npz 动作资源目录 ==="
timeout 60 find / -name '*_50hz.npz' 2>/dev/null | head -10
echo "=== E) 大文件包(动作资源常打进大 so/包) ==="
ls -la /opt/vita/aorta/ 2>/dev/null | head -20
find /opt/vita -maxdepth 4 -size +5M -type f 2>/dev/null | head -15
