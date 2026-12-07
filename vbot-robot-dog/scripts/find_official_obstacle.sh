#!/bin/bash
cd /userdata/vbot/robot_dog
. ./env.sh >/dev/null 2>&1
ros2 daemon stop >/dev/null 2>&1
sleep 1
echo "=== TOPICS ==="
ros2 topic list 2>/dev/null | grep -Ei 'grid|occup|cost|obsta|scan|cloud|point|percep|spatial|map|safe|avoid' | head -40
echo "=== SERVICES ==="
ros2 service list 2>/dev/null | grep -Ei 'percep|spatial|obsta|safe|avoid|grid|map' | head -30