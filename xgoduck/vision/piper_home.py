#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PiPER 回零/回指定姿态：分段插值、限速、超差拒绝、出错即停、结束断使能。

    python3 piper_home.py                     # 只打印计划（默认 dry-run）
    python3 piper_home.py --confirm           # 真的回零（全关节 0°）
    python3 piper_home.py --to 0,0,0,0,0,0 --confirm
    python3 piper_home.py --to 105,-3,2,-90,0,-93 --confirm   # 回你之前的姿态

安全约束：
  * 默认 dry-run，必须 --confirm
  * 单关节变化超过 120° 需要再加 --confirm-big
  * 全程 15% 速度，插值按 3 秒走完，不是一步跳过去
  * 出错码非 0、或 Ctrl-C，立即停发并断使能（不回原位，因为大动作中途回原位更危险）
"""

import argparse
import sys
import time

from piper_sdk import C_PiperInterface

RATE_HZ = 50
SPEED_PCT = 15
BIG_DELTA = 120.0
DURATION = 3.0


def parse_to(text):
    vals = [float(v) for v in text.replace(" ", "").split(",")]
    if len(vals) != 6:
        raise SystemExit("--to 要 6 个数，例如 0,0,0,0,0,0")
    return vals


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--can", default="can0")
    ap.add_argument("--to", default="0,0,0,0,0,0", help="目标六轴角度，逗号分隔")
    ap.add_argument("--confirm", action="store_true")
    ap.add_argument("--confirm-big", action="store_true")
    ap.add_argument("--duration", type=float, default=DURATION)
    args = ap.parse_args(argv)

    target = parse_to(args.to)
    p = C_PiperInterface(args.can)
    p.ConnectPort()
    time.sleep(1.0)

    def joints_deg():
        js = p.GetArmJointMsgs().joint_state
        return [getattr(js, "joint_%d" % i) / 1000.0 for i in range(1, 7)]

    def err_code():
        try:
            return p.GetArmStatus().arm_status.err_code
        except Exception:  # noqa: BLE001
            return None

    start = joints_deg()
    delta = [target[i] - start[i] for i in range(6)]
    biggest = max(abs(d) for d in delta)
    print("当前:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(start)))
    print("目标:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(target)))
    print("变化:", "  ".join("J%d=%+.1f" % (i + 1, d) for i, d in enumerate(delta)))
    print("最大单关节变化: %.1f°  |  预计耗时 %.1f 秒（%d%% 速度）"
          % (biggest, args.duration, SPEED_PCT))
    print("空间要求：机械臂从当前姿态扫到目标姿态的整个扫掠范围要留空，"
          "回全零时上方约需 60 cm、四周约 40 cm")

    if biggest < 0.5:
        print("已经在目标附近，不需要动。")
        p.DisconnectPort()
        return 0
    if biggest > BIG_DELTA and not args.confirm_big:
        print("单关节变化 %.0f° 超过 %.0f° 限值，需要额外 --confirm-big" % (biggest, BIG_DELTA))
        p.DisconnectPort()
        return 2
    if not args.confirm:
        print("\n这是计划，未执行。确认场地安全后加 --confirm。")
        p.DisconnectPort()
        return 0

    code = err_code()
    print("起始报错码:", code)
    if code not in (0, None):
        print("有报错，先别动")
        p.DisconnectPort()
        return 3

    ok = False
    t_en = time.time()
    while time.time() - t_en < 3.0:
        ok = p.EnablePiper()
        if ok:
            break
        time.sleep(0.02)
    print("使能:", ok)
    if not ok:
        try:
            p.DisablePiper()
        except Exception:  # noqa: BLE001
            pass
        p.DisconnectPort()
        return 4

    time.sleep(0.3)
    start = joints_deg()          # 使能后可能下沉，重取基准
    try:
        p.ModeCtrl(0x01, 0x01, SPEED_PCT, 0x00)
        time.sleep(0.2)
        steps = max(1, int(args.duration * RATE_HZ))
        aborted = False
        for k in range(steps + 1):
            r = k / float(steps)
            r = r * r * (3 - 2 * r)          # 平滑起步/收尾
            pose = [start[i] + (target[i] - start[i]) * r for i in range(6)]
            p.JointCtrl(*[int(round(v * 1000)) for v in pose])
            time.sleep(1.0 / RATE_HZ)
            c = err_code()
            if c not in (0, None):
                print("运动中报错 err_code=%s，立即停止" % c)
                aborted = True
                break
        if not aborted:
            for _ in range(int(1.0 * RATE_HZ)):    # 保持 1 秒
                p.JointCtrl(*[int(round(v * 1000)) for v in target])
                time.sleep(1.0 / RATE_HZ)
        time.sleep(0.3)
        now = joints_deg()
        print("结束角度:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(now)))
        print("与目标偏差:", "  ".join("J%d=%+.2f" % (i + 1, now[i] - target[i])
                                  for i in range(6)))
        code = err_code()
        print("结束报错码:", code)
    except KeyboardInterrupt:
        print("Ctrl-C：停止并断使能")
    finally:
        try:
            p.DisablePiper()
        except Exception:  # noqa: BLE001
            pass
        p.DisconnectPort()
        print("已断使能")
    return 0


if __name__ == "__main__":
    sys.exit(main())
