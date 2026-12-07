#!/bin/bash
# 用设备自己的凭据起雷达/感知服务（vbot 在 sudoers 里，只是需要密码）
echo vbot | sudo -S -p '' systemctl start lidar.service perception.service spatial_service.service 2>&1 | head -5
sleep 8
for s in lidar perception spatial_service; do
  printf '%s: ' "$s"
  systemctl is-active "$s"
done
echo "--- vanjee 进程 ---"
ps -eo pid,pcpu,etime,args | grep -i vanjee | grep -v grep | head -3
echo "--- 雷达 hz ---"
. /userdata/vbot/robot_dog/env.sh 2>/dev/null || . /tmp/dog_env.sh
timeout 14 aorta topic hz /lidar_points 2>&1 | tail -3