#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读 PiPER 状态：固件/协议版本、使能状态、六轴角度、末端位姿、夹爪。不使能、不动。"""

import sys
import time

from piper_sdk import C_PiperInterface

can = sys.argv[1] if len(sys.argv) > 1 else "can0"
p = C_PiperInterface(can)
p.ConnectPort()
time.sleep(1.0)


def v(name):
    fn = getattr(p, name, None)
    if fn is None:
        return "缺失"
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return "出错: %s" % exc


print("SDK 版本 :", v("GetCurrentSDKVersion"))
print("协议版本 :", v("GetCurrentProtocolVersion"))
print("固件版本 :", v("GetPiperFirmwareVersion"))
print("接口版本 :", v("GetCurrentInterfaceVersion"))
print("使能状态 :", v("GetArmEnableStatus"))

jm = p.GetArmJointMsgs()
js = jm.joint_state
deg = [getattr(js, "joint_%d" % i) / 1000.0 for i in range(1, 7)]
print("六轴角度(deg):", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(deg)))

ep = p.GetArmEndPoseMsgs().end_pose
print("末端位姿: X=%.1f Y=%.1f Z=%.1f mm | RX=%.2f RY=%.2f RZ=%.2f deg"
      % (ep.X_axis / 1000.0, ep.Y_axis / 1000.0, ep.Z_axis / 1000.0,
         ep.RX_axis / 1000.0, ep.RY_axis / 1000.0, ep.RZ_axis / 1000.0))

gm = p.GetArmGripperMsgs().gripper_state
print("夹爪: 角度=%.1f mm 力矩=%.2f N·m"
      % (gm.grippers_angle / 1000.0, gm.grippers_effort / 1000.0))
print("CAN 帧率:", v("GetCanFps"))

p.DisconnectPort()
print("\n已断开（全程未使能，臂不会动）")
