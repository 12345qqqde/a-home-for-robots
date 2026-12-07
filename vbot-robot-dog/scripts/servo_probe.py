#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""servo_probe.py —— 15 秒探针：
1. /servo/status (lowlevel_msg/ServoStatuses)：频率、关节名、扭矩分布、故障位
2. /voice/event (aorta_msgs/VoiceEvent)：有没有事件流过
3. /imu_raw：撞击时的加速度冲击备选信号
"""
import sys
import time

DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 15.0

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from rclpy.context import Context
from rclpy.executors import SingleThreadedExecutor
from lowlevel_msg.msg import ServoStatuses
from sensor_msgs.msg import Imu
from aorta_msgs.msg import VoiceEvent

ctx = Context()
ctx.init()
n = Node("servo_probe", context=ctx)
ex = SingleThreadedExecutor(context=ctx)
ex.add_node(n)

q = QoSProfile(depth=4, reliability=ReliabilityPolicy.BEST_EFFORT,
               history=HistoryPolicy.KEEP_LAST)

srv = {"n": 0, "t0": None, "t_last": None, "gaps": [], "first": None,
       "torques": [], "cur": [], "faults": {}}
imu = {"n": 0, "amps": []}
voice = {"n": 0, "last": None}


def on_servo(m):
    now = time.time()
    if srv["t0"] is None:
        srv["t0"] = now
        srv["first"] = m
    if srv["t_last"] is not None:
        srv["gaps"].append(now - srv["t_last"])
    srv["t_last"] = now
    srv["n"] += 1
    if len(m.statuses):
        tot_t = 0.0
        tot_c = 0.0
        for s in m.statuses:
            tot_t += abs(float(s.motion_torque or 0.0))
            tot_c += abs(float(s.hw_current_ma or 0.0))
            if s.hw_stall_fault:
                srv["faults"].setdefault("stall:" + s.joint_name, 0)
                srv["faults"]["stall:" + s.joint_name] += 1
            if s.hw_position_protection_fault:
                srv["faults"].setdefault("pos:" + s.joint_name, 0)
                srv["faults"]["pos:" + s.joint_name] += 1
            if s.hw_current_fault:
                srv["faults"].setdefault("cur:" + s.joint_name, 0)
                srv["faults"]["cur:" + s.joint_name] += 1
        srv["torques"].append(tot_t)
        srv["cur"].append(tot_c)


def on_imu(m):
    imu["n"] += 1
    a = m.linear_acceleration
    imu["amps"].append((a.x * a.x + a.y * a.y + a.z * a.z) ** 0.5)


def on_voice(m):
    voice["n"] += 1
    voice["last"] = m


n.create_subscription(ServoStatuses, "/servo/status", on_servo, q)
n.create_subscription(Imu, "/imu_raw", on_imu, q)
n.create_subscription(VoiceEvent, "/voice/event", on_voice, q)

t0 = time.time()
while time.time() - t0 < DUR:
    ex.spin_once(timeout_sec=0.2)

print("=== SERVO ===")
print("msgs=%d  hz=%.1f" % (srv["n"], srv["n"] / DUR if DUR else 0))
if srv["gaps"]:
    g = sorted(srv["gaps"])
    print("gap p50=%.3fs p90=%.3fs max=%.3fs" % (
        g[len(g) // 2], g[int(len(g) * 0.9)], g[-1]))
if srv["first"] is not None:
    names = [s.joint_name for s in srv["first"].statuses]
    print("joints(%d): %s" % (len(names), ", ".join(names[:16])))
    for s in srv["first"].statuses[:4]:
        print("  %s: torque=%.3f cur=%dma stall=%s posfault=%s ang %.2f->%.2f" % (
            s.joint_name, s.motion_torque, int(s.hw_current_ma),
            s.hw_stall_fault, s.hw_position_protection_fault,
            s.joint_target_angle, s.joint_current_angle))
if srv["torques"]:
    tt = sorted(srv["torques"])
    cc = sorted(srv["cur"])
    print("sum|torque| p50=%.2f p90=%.2f max=%.2f" % (
        tt[len(tt) // 2], tt[int(len(tt) * 0.9)], tt[-1]))
    print("sum|current| p50=%dma p90=%dma max=%dma" % (
        int(cc[len(cc) // 2]), int(cc[int(len(cc) * 0.9)]), int(cc[-1])))
print("faults:", srv["faults"] if srv["faults"] else "none")
print("=== IMU ===  n=%d  |a| p50=%.2f max=%.2f" % (
    imu["n"], sorted(imu["amps"])[len(imu["amps"]) // 2] if imu["amps"] else -1,
    max(imu["amps"]) if imu["amps"] else -1))
print("=== VOICE ===  n=%d last=%r" % (voice["n"], voice["last"]))
n.destroy_node()
ctx.shutdown()
