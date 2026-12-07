import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy, DurabilityPolicy
from nav_msgs.msg import Odometry
from sensor_msgs.msg import Imu, PointCloud2
import time

class Probe(Node):
    def __init__(self):
        super().__init__('probe')
        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                         history=HistoryPolicy.KEEP_LAST, depth=5,
                         durability=DurabilityPolicy.VOLATILE)
        self.n = {}
        self.last = {}
        self.create_subscription(Odometry, '/odometry', lambda m: self.hit('odom', m), qos)
        self.create_subscription(Imu, '/imu_raw', lambda m: self.hit('imu', m), qos)
        self.create_subscription(PointCloud2, '/lidar_points', lambda m: self.hit('lidar', m), qos)

    def hit(self, k, m):
        self.n[k] = self.n.get(k, 0) + 1
        self.last[k] = m

rclpy.init()
node = Probe()
t0 = time.time()
while time.time() - t0 < 10:
    rclpy.spin_once(node, timeout_sec=0.3)
print('=== 10 秒内收到 ===')
for k in ('odom', 'imu', 'lidar'):
    c = node.n.get(k, 0)
    print(f'  {k}: {c} 条  ({c/10:.1f} Hz)')
m = node.last.get('odom')
if m:
    p = m.pose.pose.position
    print(f'  位姿 x={p.x:.3f} y={p.y:.3f} z={p.z:.3f}')
    print(f'  frame_id={m.header.frame_id}')
m = node.last.get('lidar')
if m:
    print(f'  点云 {m.width}x{m.height} fields={[f.name for f in m.fields]} frame={m.header.frame_id}')
m = node.last.get('imu')
if m:
    a = m.angular_velocity
    print(f'  IMU 角速度 {a.x:.3f} {a.y:.3f} {a.z:.3f}')
rclpy.shutdown()
