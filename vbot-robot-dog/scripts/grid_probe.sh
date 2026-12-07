#!/bin/bash
cd /userdata/vbot/robot_dog
. ./env.sh >/dev/null 2>&1
echo "=== TYPE ==="
ros2 topic type /grid_map/compressed 2>/dev/null
echo "=== HZ ==="
timeout 8 ros2 topic hz /grid_map/compressed 2>/dev/null | head -3
echo "=== MSG DEF ==="
T=$(ros2 topic type /grid_map/compressed 2>/dev/null)
ros2 interface show "$T" 2>/dev/null | head -40
echo "=== ONE SAMPLE (truncated) ==="
timeout 10 ros2 topic echo /grid_map/compressed --once --field info 2>/dev/null | head -30