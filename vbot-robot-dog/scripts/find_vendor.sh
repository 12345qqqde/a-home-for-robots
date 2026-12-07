#!/bin/bash
exec 2>&1
echo "=== 顶层厂商目录 ==="
ls -la /oem /app /opt 2>/dev/null | head -60
echo "=== 机型/品牌线索 ==="
cat /etc/hostname 2>/dev/null
cat /proc/device-tree/model 2>/dev/null; echo
ls /opt/vita 2>/dev/null
echo "=== aorta 服务全清单（找 robot_info / geometry / footprint）==="
cd /userdata/vbot/robot_dog 2>/dev/null && . ./env.sh >/dev/null 2>&1
timeout 25 aorta --group default service list 2>/dev/null | head -80
echo "=== 话题里带 robot/info/param 的 ==="
timeout 20 ros2 topic list 2>/dev/null | grep -iE 'robot|info|param|desc|geom|footprint' | head -20
echo "=== 厂商配置文件（非 ROS）==="
find /oem /app -maxdepth 4 -type f \( -name '*.json' -o -name '*.json5' -o -name '*.yaml' -o -name '*.toml' -o -name '*.ini' -o -name '*.cfg' \) 2>/dev/null | head -50
echo "=== DONE ==="
