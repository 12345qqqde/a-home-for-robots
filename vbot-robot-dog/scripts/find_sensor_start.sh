#!/bin/bash
. /userdata/vbot/robot_dog/env.sh
echo "=== try systemctl start (expect auth fail) ==="
systemctl start lidar.service 2>&1 | head -2
echo "=== aorta services matching lidar/percep/slam/spatial/system ==="
timeout 20 aorta service list 2>/dev/null | grep -iE "lidar|percep|slam|spatial|system|sensor|camera|stereo" | head -40
echo "=== systemd unit files (can we see ExecStart?) ==="
systemctl cat lidar.service 2>&1 | head -12
