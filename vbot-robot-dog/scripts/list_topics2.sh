#!/bin/bash
# 列话题 —— 必须带 ROS_LOCALHOST_ONLY=1（dog_node 同款环境），否则只能看到 4 个话题
source /userdata/vbot/robot_dog/env.sh
python3 - <<'EOF'
import rclpy
from rclpy.node import Node
import time
rclpy.init()
n = Node("topic_lister3")
time.sleep(12.0)
names = n.get_topic_names_and_types()
print("TOTAL %d topics" % len(names))
for name, types in sorted(names):
    print("%s  [%s]" % (name, ",".join(types)))
n.destroy_node()
rclpy.shutdown()
EOF
