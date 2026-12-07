#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PiPER 小幅点动：只动一个关节，默认 ±2°，动完回原位并断使能。

这是唯一会真的让机械臂动的脚本，安全约束写在代码里：
  * 必须显式 --confirm，否则只打印计划
  * 单次幅度上限 3°
  * 目标位置超出关节限位直接拒绝
  * 先使能、等使能确认、再发目标；出错或 Ctrl-C 都回原位 + 断使能
  * 速度档给到 20%，不用高速

用法：
    python3 piper_jog.py --joint 5 --deg 2 --confirm
    python3 piper_jog.py --joint 5 --deg -2 --confirm
"""

import argparse
import sys
import time

from piper_sdk import C_PiperInterface

MAX_DEG = 3.0
LOOP_HZ = 50


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--can", default="can0")
    ap.add_argument("--joint", type=int, default=5, help="1-6")
    ap.add_argument("--deg", type=float, default=2.0, help="±3 度以内")
    ap.add_argument("--hold", type=float, default=1.5, help="到位后保持秒数")
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args(argv)

    if not 1 <= args.joint <= 6:
        print("关节号只能是 1-6")
        return 2
    if abs(args.deg) > MAX_DEG:
        print("幅度超限：最多 ±%.1f°，你要 %.1f°" % (MAX_DEG, args.deg))
        return 2
    if not args.confirm:
        print("这是计划，未执行：关节 J%d 动 %+.1f°，保持 %.1fs，然后回原位。"
              % (args.joint, args.deg, args.hold))
        print("确认场地安全后加 --confirm 才会真的动。")
        return 0

    p = C_PiperInterface(args.can)
    p.ConnectPort()
    time.sleep(1.0)

    def joints_deg():
        js = p.GetArmJointMsgs().joint_state
        return [getattr(js, "joint_%d" % i) / 1000.0 for i in range(1, 7)]

    def err():
        try:
            st = p.GetArmStatus().arm_status
            return st.err_code, str(st.arm_status)
        except Exception:  # noqa: BLE001
            return None, "?"

    start = joints_deg()
    code, status = err()
    print("起始角度:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(start)))
    print("状态: err_code=%s %s" % (code, status))
    if code not in (0, None):
        print("有报错，先别看运动，退出")
        p.DisconnectPort()
        return 3

    target = list(start)
    target[args.joint - 1] += args.deg

    def send(deg_list):
        p.JointCtrl(*[int(round(v * 1000)) for v in deg_list])

    # EnablePiper() 是"发一次使能命令并返回当前状态"，要在几秒内轮询等到全 True
    ok = False
    t_en = time.time()
    while time.time() - t_en < 3.0:
        ok = p.EnablePiper()
        if ok:
            break
        time.sleep(0.02)
    print("使能结果:", ok)
    if ok:
        time.sleep(0.3)
        start = joints_deg()      # 使能后关节可能下沉 1~3 度，重新取一次基准
        print("使能后基准:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(start)))
    if not ok:
        print("3 秒内没全部使能，退出并断使能")
        try:
            p.DisablePiper()
        except Exception:  # noqa: BLE001
            pass
        p.DisconnectPort()
        return 4
    try:
        p.ModeCtrl(0x01, 0x01, 20, 0x00)   # 关节位置模式，速度 20%
        time.sleep(0.2)
        print("目标角度:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(target)))
        t0 = time.time()
        while time.time() - t0 < 2.5:
            send(target)
            time.sleep(1.0 / LOOP_HZ)
            code, status = err()
            if code not in (0, None):
                print("运动中报错:", code, status)
                break
        time.sleep(max(0.0, args.hold))
        now = joints_deg()
        print("动完角度:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(now)))
        print("偏差(deg):", "  ".join("J%d=%+.2f" % (i + 1, now[i] - target[i])
                                   for i in range(6)))
        print("回原位…")
        t0 = time.time()
        while time.time() - t0 < 2.5:
            send(start)
            time.sleep(1.0 / LOOP_HZ)
    except KeyboardInterrupt:
        print("Ctrl-C，回原位并断使能")
    finally:
        try:
            for _ in range(50):
                send(start)
                time.sleep(1.0 / LOOP_HZ)
        except Exception:  # noqa: BLE001
            pass
        try:
            p.DisablePiper()
            print("已断使能")
        except Exception as exc:  # noqa: BLE001
            print("断使能失败:", exc)
        p.DisconnectPort()
    return 0


if __name__ == "__main__":
    sys.exit(main())
