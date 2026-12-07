#!/usr/bin/env python3
"""fake_aorta.py —— 本地替身，用来在**没有狗**的情况下验证 dog_node 的常驻流架构。

模拟官方 CLI 的输出形态：
  topic echo <topic>        → 持续输出 `--- Message N ---` + protobuf-text 块
  service call /get_jpeg_images → response: 里带两个 data:[...] JPEG 字节数组
  action send               → 打印 --goal-id / --goal-secret
  action wait               → 打印 Status: SUCCEEDED
  service call 其它          → 打印 status: SUCCESS

验证点：进程数恒定、解析正确、看门狗不误杀、动作串行。
"""
import json
import math
import random
import sys
import time

TOPIC = None


def emit_lidar(n):
    pts = []
    for i in range(360):
        a = i * math.pi / 180.0
        d = 2.0 + 1.5 * math.sin(a * 3 + n * 0.1)
        x, y, z = d * math.cos(a), d * math.sin(a), 0.05
        import struct
        b = struct.pack("<fff", x, y, z)
        pts.extend(b)
        pts.extend([0] * 14)          # stride 26
    print("--- Message %d ---" % n)
    print("frame_id: \"vita_lidar\"")
    print("point_stride: 26")
    print("data: [%s]" % ", ".join(str(v) for v in pts))
    sys.stdout.flush()


def emit_odom(n):
    print("--- Message %d ---" % n)
    print("frame_id: \"map\"")
    print("child_frame_id: \"odom\"")
    print("publisher_node: \"slam_node\"")
    print("pose_position: { x: %.4f, y: %.4f, z: 0.32 }" % (
        0.1 * n, 0.05 * n))
    print("pose_orientation: { z: %.4f, w: %.4f }" % (
        math.sin(n * 0.05), math.cos(n * 0.05)))
    sys.stdout.flush()


def emit_loco(n):
    print("--- Message %d ---" % n)
    print("posture: \"STANDING\"")
    print("motion: \"IDLE\"")
    print("current_action: \"RL_TROT\"")
    print("source: \"fsm\"")
    print("heartbeat_seq: %d" % (100000 + n))
    sys.stdout.flush()


def emit_bms(n):
    print("--- Message %d ---" % n)
    print("soc_percent: %.1f" % (60 - n * 0.001))
    print("soh_percent: 97")
    print("voltage_mv: 40830")
    print("current_ma: -1390")
    print("is_charger_connected: false")
    print("charge_state: \"IDLE\"")
    sys.stdout.flush()


def emit_generic(n, name):
    print("--- Message %d ---" % n)
    print("%s: { seq: %d }" % (name, n))
    sys.stdout.flush()


def main():
    args = sys.argv[1:]
    if not args:
        return 0
    if args[0] == "topic" and len(args) >= 3:
        topic = args[2]
        n = 0
        rate = 0.2 if "lidar" in topic else 0.3
        while True:
            n += 1
            if "lidar" in topic:
                emit_lidar(n)
            elif "odometry" in topic:
                emit_odom(n)
            elif "locomotion" in topic:
                emit_loco(n)
            elif "bms" in topic:
                emit_bms(n)
            else:
                emit_generic(n, "status")
            time.sleep(rate)
    if args[0] == "service" and len(args) >= 3:
        svc = args[2]
        if "get_jpeg_images" in svc:
            # 最小合法 JPEG（1x1）
            jpg = bytes.fromhex(
                "ffd8ffe000104a46494600010100000100010000ffdb004300"
                "03020202020203020202030303030406040404040408060605"
                "0609080a0a090809090a0c0f0c0a0b0e0b09090d110d0e0f10"
                "1011100a0c12131210130f101010ffc9000b08000100010101"
                "1100ffcc000600101005ffda0008010100003f00d2cf20ffd9")
            arr = ", ".join(str(b) for b in jpg)
            print("publisher_node: \"stereo_camera\"")
            print("response:")
            print("  frame_id: \"stereo_left\"")
            print("  data: [%s]" % arr)
            print("  data: [%s]" % arr)
            sys.stdout.flush()
            return 0
        print("status: SUCCESS,")
        print("message: \"ok\"")
        sys.stdout.flush()
        return 0
    if args[0] == "action":
        sub = args[1] if len(args) > 1 else ""
        if sub == "send":
            print("Goal accepted.")
            print("--goal-id 11111111-2222-3333-4444-555555555555")
            print("--goal-secret abcdef0123456789")
            print("Status: ACCEPTED")
            sys.stdout.flush()
            return 0
        if sub == "wait":
            time.sleep(0.4)
            print("Observed terminal public status: SUCCEEDED")
            print("Status: SUCCEEDED")
            print('Result: { "duration_ms": 1800, "error_category": "NONE" }')
            sys.stdout.flush()
            return 0
        if sub == "cancel":
            print("Status: CANCELED")
            sys.stdout.flush()
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
