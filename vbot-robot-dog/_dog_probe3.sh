#!/bin/bash
echo "===== start_vita_slam.sh"; head -40 /app/service/start_vita_slam.sh 2>&1
echo "===== start_lidar.sh"; head -30 /app/service/start_lidar.sh 2>&1
echo "===== polkit/logind"; id; ls -l /app/service 2>/dev/null | head -12
