#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PiPER 夹爪控制：开合到指定位置，带位移与电流反馈。默认 dry-run。

    python3 piper_gripper.py --open            # 张到 70 mm（默认）
    python3 piper_gripper.py --pos 30          # 到 30 mm
    python3 piper_gripper.py --close           # 收到 0 mm
    以上都只在 dry-run 打印计划；加 --confirm 才执行。

单位按 SDK 定义：位置 0.001 mm（0–70 mm），力矩 0.001，范围 0–5000（默认 1000）。
夹爪使能靠 GripperCtrl 的 code=1，动完 code=0 失能；机械臂同时使能以保持姿态。
"""

import argparse
import sys
import time

from piper_sdk import C_PiperInterface

RATE_HZ = 30
EFFORT = 1000       # 0.001 单位，约 1.0，够轻夹
HOLD_S = 1.5


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--can", default="can0")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--open", action="store_true", help="张到 70 mm")
    g.add_argument("--close", action="store_true", help="收到 0 mm")
    g.add_argument("--pos", type=float, default=None, help="目标位置 mm，0-70")
    ap.add_argument("--effort", type=int, default=EFFORT, help="0-5000")
    ap.add_argument("--hold", type=float, default=HOLD_S)
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args(argv)

    if args.pos is not None:
        target_mm = args.pos
    elif args.close:
        target_mm = 0.0
    else:
        target_mm = 70.0
    if not 0.0 <= target_mm <= 70.0:
        print("位置超出 0–70 mm")
        return 2
    if not 0 <= args.effort <= 5000:
        print("力矩超出 0–5000")
        return 2

    p = C_PiperInterface(args.can)
    p.ConnectPort()
    time.sleep(1.0)

    def gstate():
        gs = p.GetArmGripperMsgs().gripper_state
        return gs.grippers_angle / 1000.0, gs.grippers_effort / 1000.0, gs.status_code

    now_mm, eff, _ = gstate()
    print("夹爪当前: %.1f mm，力矩 %.2f" % (now_mm, eff))
    print("目标: %.1f mm，力矩 %.0f（0.001 单位），保持 %.1fs" % (target_mm, args.effort, args.hold))
    if not args.confirm:
        print("\n这是计划，未执行。确认夹爪里没有手指/线/零件后加 --confirm。")
        p.DisconnectPort()
        return 0

    # 机械臂使能，避免夹爪动作时机身下沉乱动
    ok = False
    t_en = time.time()
    while time.time() - t_en < 3.0:
        ok = p.EnablePiper()
        if ok:
            break
        time.sleep(0.02)
    print("机械臂使能:", ok)
    if not ok:
        p.DisconnectPort()
        return 4

    raw = int(round(target_mm * 1000))
    try:
        # code=1 使能夹爪，code=3 使能并清错
        p.GripperCtrl(raw, args.effort, 0x03)
        t0 = time.time()
        while time.time() - t0 < args.hold:
            p.GripperCtrl(raw, args.effort, 0x03)
            time.sleep(1.0 / RATE_HZ)
        time.sleep(0.3)
        mm, e, st = gstate()
        print("到位: %.1f mm（目标 %.1f）  力矩 %.2f" % (mm, target_mm, e))
        print("夹爪状态码: %s（0 正常）" % st)
    except KeyboardInterrupt:
        print("Ctrl-C")
    finally:
        try:
            p.GripperCtrl(raw, args.effort, 0x00)   # 夹爪失能
            p.DisablePiper()
        except Exception:  # noqa: BLE001
            pass
        p.DisconnectPort()
        print("夹爪与机械臂均已失能")
    return 0


if __name__ == "__main__":
    sys.exit(main())
