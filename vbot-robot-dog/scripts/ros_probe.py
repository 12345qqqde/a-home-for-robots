#!/usr/bin/env python3
"""ROS2 侧传感器探针：不依赖 aorta CLI schema 注册表，直接验证桥接话题是否在出数据。"""
import sys, time
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy

from sensor_msgs.msg import PointCloud2
from nav_msgs.msg import Odometry
from vision_msgs.msg import Detection2DArray
from foxglove_msgs.msg import CompressedImage
from lowlevel_msg.msg import BmsState

COUNT = {"lidar": 0, "odom": 0, "det": 0, "grid": 0, "bms": 0}
LAST = {}


class Probe(Node):
    def __init__(self):
        super().__init__("ros_probe")
        be = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                        history=HistoryPolicy.KEEP_LAST, depth=2)
        self.create_subscription(PointCloud2, "/lidar_points", self.cb_lidar, be)
        self.create_subscription(Odometry, "/odometry", self.cb_odom, be)
        self.create_subscription(Detection2DArray, "/perception/detections2d", self.cb_det, be)
        self.create_subscription(CompressedImage, "/grid_map/compressed", self.cb_grid, be)
        self.create_subscription(BmsState, "/bms_state", self.cb_bms, be)

    def cb_lidar(self, m):
        COUNT["lidar"] += 1
        LAST["lidar"] = (m.width, m.height, m.point_step, m.header.frame_id)

    def cb_odom(self, m):
        COUNT["odom"] += 1
        p = m.pose.pose.position
        LAST["odom"] = (round(p.x, 3), round(p.y, 3), round(p.z, 3))

    def cb_det(self, m):
        COUNT["det"] += 1

    def cb_grid(self, m):
        COUNT["grid"] += 1
        LAST["grid"] = (m.format, len(m.data))

    def cb_bms(self, m):
        COUNT["bms"] += 1
        LAST["bms"] = (m.soc_percent, m.is_charger_connected, m.charge_state)


def main():
    rclpy.init()
    n = Probe()
    t0 = time.time()
    while time.time() - t0 < 8.0:
        rclpy.spin_once(n, timeout_sec=0.1)
    print("COUNTS", COUNT)
    print("LAST", LAST)
    n.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
