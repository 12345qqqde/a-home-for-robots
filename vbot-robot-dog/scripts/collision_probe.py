#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""collision_probe.py —— 采集真撞检测的三路原始信号：
/bms_state  电流（总 + 4 路 adc_motor_current）
/imu_raw    |a|
/odometry   速度（v 是否≈0：顶着东西走不动）
输出 jsonl 落 /tmp/collision_probe.jsonl，供离线定阈值。
用法: python3 collision_probe.py <秒> [标签]
"""
import json
import sys
import time

DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
TAG = sys.argv[2] if len(sys.argv) > 2 else "unlabeled"

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from lowlevel_msg.msg import BmsState
from sensor_msgs.msg import Imu
from nav_msgs.msg import Odometry

OUT = open("/tmp/collision_probe.jsonl", "a", buffering=1)

ctx = Context()
ctx.init()
n = Node("collision_probe", context=ctx)
ex = SingleThreadedExecutor(context=ctx)
ex.add_node(n)
q = QoSProfile(depth=4, reliability=ReliabilityPolicy.BEST_EFFORT,
               history=HistoryPolicy.KEEP_LAST)

st = {"bms": 0, "imu": 0, "odom": 0, "t0": time.time()}


def on_bms(m):
    st["bms"] += 1
    OUT.write(json.dumps({
        "ch": "bms", "t": time.time(), "cur": int(m.current_ma),
        "m1": int(m.adc_motor_current_1), "m2": int(m.adc_motor_current_2),
        "m3": int(m.adc_motor_current_3), "m4": int(m.adc_motor_current_4),
        "alarm": int(m.alarm)}) + "\n")


def on_imu(m):
    st["imu"] += 1
    a = m.linear_acceleration
    OUT.write(json.dumps({
        "ch": "imu", "t": time.time(),
        "a": round((a.x * a.x + a.y * a.y + a.z * a.z) ** 0.5, 3),
        "ax": round(a.x, 3), "ay": round(a.y, 3), "az": round(a.z, 3)}) + "\n")


def on_odom(m):
    st["odom"] += 1
    p = m.twist.twist
    OUT.write(json.dumps({
        "ch": "odom", "t": time.time(),
        "vx": round(p.linear.x, 4), "wz": round(p.angular.z, 4)}) + "\n")


n.create_subscription(BmsState, "/bms_state", on_bms, q)
n.create_subscription(Imu, "/imu_raw", on_imu, q)
n.create_subscription(Odometry, "/odometry", on_odom, q)

OUT.write(json.dumps({"ch": "meta", "t": st["t0"], "tag": TAG,
                      "dur": DUR}) + "\n")
while time.time() - st["t0"] < DUR:
    ex.spin_once(timeout_sec=0.2)
OUT.write(json.dumps({"ch": "done", "t": time.time(),
                      "bms": st["bms"], "imu": st["imu"],
                      "odom": st["odom"]}) + "\n")
print("bms=%d imu=%d odom=%d" % (st["bms"], st["imu"], st["odom"]))
n.destroy_node()
ctx.shutdown()
