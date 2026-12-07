#!/bin/bash
source /tmp/dog_env.sh 2>/dev/null
echo "=== aorta echo head ==="
timeout 8 aorta topic echo /slam/grid_map/compressed --count 1 2>/dev/null | head -c 400 | cat -v | head -20
echo ""
echo "=== ros2 side ==="
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_DOMAIN_ID=178 ROS_LOCALHOST_ONLY=1
ros2 topic list 2>/dev/null | grep -iE 'map|grid|occup|slam|pose'
echo "=== ros2 type ==="
ros2 topic info /slam/grid_map/compressed 2>/dev/null
echo "=== rclpy ==="
python3 -c "import rclpy; print('rclpy OK')" 2>&1 | tail -1
echo "=== schema get ==="
aorta schema get --hash 2c772605856a2c37af3a9670b853232747937f593568a3e225a261105f97e833 2>&1 | head -5