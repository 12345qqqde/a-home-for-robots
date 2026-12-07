#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
ROSENV='source /opt/vita/ros/humble/setup.bash; source /opt/vita/aorta/ros/local_setup.bash; export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1'
echo "=== collector restart ==="
pkill -f 'dog_collector[.]py'; sleep 1
cd /tmp && setsid nohup python3 /tmp/dog_collector.py </dev/null >>/tmp/dog_collector.log 2>&1 & disown
sleep 2
echo "=== mapping mode 2 ==="
timeout 20 aorta service call /slam/set_slam_mode '{"mode":2}' -t 10 2>&1 | grep -E 'status:|message:' | head -4
echo "=== dumper start ==="
pkill -f 'grid_map_du[m]per'; sleep 1
cd /tmp && setsid nohup bash -c "$ROSENV; exec python3 /tmp/grid_map_dumper.py" </dev/null >/tmp/grid_map_dumper.log 2>&1 & disown
sleep 16
echo "=== slam status ==="
timeout 10 aorta topic echo /slam/status --count 1 2>/dev/null | grep -E 'operation_mode|map_status|context|num_keyframes' | head -5
echo "=== files ==="; ls -l /tmp/grid_map.png /tmp/grid_map.jpg 2>/dev/null; cat /tmp/grid_map.json 2>/dev/null; echo
echo "=== dumper log ==="; tail -6 /tmp/grid_map_dumper.log
echo "=== threads ==="; ps -eL --no-headers 2>/dev/null | wc -l