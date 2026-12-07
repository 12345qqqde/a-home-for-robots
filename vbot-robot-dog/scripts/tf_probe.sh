#!/bin/bash
cd /userdata/vbot/robot_dog
. ./env.sh >/dev/null 2>&1
echo "=== TF frames ==="
timeout 8 ros2 topic echo /tf --once 2>/dev/null | grep -E 'frame_id|child_frame' | head -20
echo "=== TF static ==="
timeout 8 ros2 topic echo /tf_static --once 2>/dev/null | grep -E 'frame_id|child_frame|x:|y:|z:' | head -40
echo "=== URDF / body dims on disk ==="
ls /opt/vita/ 2>/dev/null | head -20
find /opt/vita /userdata -maxdepth 4 -iname '*.urdf' -o -maxdepth 4 -iname '*.xacro' 2>/dev/null | head -10