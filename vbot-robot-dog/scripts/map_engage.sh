#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== POST slam_mode 2 ==="
curl -s -m 25 -X POST -d '{"mode":2}' http://127.0.0.1:8766/api/slam_mode | head -c 600; echo
sleep 3
echo "=== query_map ==="
timeout 25 aorta service call /slam/query_map '{"max_points":50000,"hor_fov":180,"ver_fov":90}' -t 15 2>&1 | grep -E 'status:|message:|point_count|frame_id' | head -6
echo "=== grid_map echo 10s ==="
timeout 12 aorta topic echo /grid_map/compressed --count 1 2>&1 | head -c 300 | cat -v
echo ""
echo "=== ros2 hz 8s ==="
bash -c 'source /opt/vita/ros/humble/setup.bash 2>/dev/null; source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null; export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1; timeout 8 ros2 topic hz /grid_map/compressed 2>&1 | tail -3'