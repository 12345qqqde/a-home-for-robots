#!/bin/bash
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
rm -f /tmp/grid_map.png /tmp/grid_map.jpg /tmp/grid_map.json
cd /tmp && setsid nohup python3 /tmp/grid_map_dumper.py </dev/null >/tmp/grid_map_dumper.log 2>&1 & disown
sleep 12
echo "=== log ==="; head -5 /tmp/grid_map_dumper.log
echo "=== meta ==="; cat /tmp/grid_map.json 2>/dev/null
echo ""
echo "=== files ==="; ls -l /tmp/grid_map.* 2>/dev/null