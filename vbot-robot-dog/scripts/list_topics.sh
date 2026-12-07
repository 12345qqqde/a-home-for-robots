#!/bin/bash
# 枚举狗上所有 ROS2 话题（rclpy graph API，绕开坏掉的 ros2 CLI）
export ROS_DOMAIN_ID=178
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
source /opt/vita/ros/humble/setup.bash 2>/dev/null
for p in vision_msgs uwb_msgs uwb_location speech_msgs software_msgs slam_msgs peripheral_msgs lowlevel_msg function_msgs foxglove_msgs firmware_version_msgs camera_msgs aorta_msgs; do
  source /opt/vita/aorta/ros/$p/share/$p/local_setup.bash 2>/dev/null
done
python3 - <<'EOF'
import rclpy
from rclpy.node import Node
import time
rclpy.init()
n = Node("topic_lister2")
for w in (5, 15, 30):
    time.sleep(w - (5 if w == 15 else 15 if w == 30 else 0))
    names = n.get_topic_names_and_types()
    print("== after ~%ds: %d topics" % (w, len(names)))
    if w == 30:
        for name, types in sorted(names):
            print("%s  [%s]" % (name, ",".join(types)))
        print("== nodes:")
        for nm, ns in sorted(n.get_node_names_and_namespaces()):
            print(ns + nm)
n.destroy_node()
rclpy.shutdown()
EOF
