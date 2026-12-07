#!/bin/bash
# 探 ROS2 桥：雷达/里程计能否用 rclpy 二进制订阅（避开 2MB/条的文本 dump）
source /opt/vita/ros/humble/setup.bash 2>/dev/null
source /opt/vita/aorta/ros/local_setup.bash 2>/dev/null
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_DOMAIN_ID=178
export ROS_LOCALHOST_ONLY=1
export PYTHONUNBUFFERED=1
echo "=== rclpy ==="
python3 -c "import rclpy;print('rclpy OK')" 2>&1 | tail -1
echo "=== topics (lidar/odom/scan/point) ==="
timeout 20 ros2 topic list 2>/dev/null | grep -iE "lidar|odom|scan|point|cloud" | head -20
echo "=== types ==="
for t in /lidar_points /odometry /scan; do
  printf "%-16s %s\n" "$t" "$(timeout 12 ros2 topic type $t 2>&1 | head -1)"
done
echo "=== rclpy subscribe test ==="
timeout 25 python3 - <<'PY' 2>&1 | tail -12
import time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
try:
    from sensor_msgs.msg import PointCloud2
except Exception as e:
    print("import PointCloud2 fail", e); raise SystemExit
rclpy.init()
n = Node("probe")
got = []
q = QoSProfile(depth=2, reliability=ReliabilityPolicy.BEST_EFFORT,
               history=HistoryPolicy.KEEP_LAST)
def cb(m):
    got.append((len(m.data), m.point_step, m.width, m.height, m.frame_id))
n.create_subscription(PointCloud2, "/lidar_points", cb, q)
t0 = time.time()
while time.time() - t0 < 12:
    rclpy.spin_once(n, timeout_sec=0.2)
print("msgs", len(got))
for g in got[:3]:
    print("  bytes=%d point_step=%d w=%d h=%d frame=%s" % g)
if got:
    print("rate=%.2f Hz" % (len(got) / 12.0))
n.destroy_node(); rclpy.shutdown()
PY
