#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PiPER 小范围随意动：在当前姿态附近随机小幅摆动，慢速、限幅，动完回原位并断使能。

    python3 piper_wiggle.py                          # dry-run，只打印计划
    python3 piper_wiggle.py --confirm                # 真的动：±4°，3 组
    python3 piper_wiggle.py --amp 3 --cycles 4 --confirm

安全约束：
  * 默认 dry-run，必须 --confirm
  * 幅度上限 ±8°（--amp 超过会拒绝），是在"当前姿态"附近，不是回零
  * 全程 15% 速度、平滑插值，每组 1.2 秒
  * 出错码非 0 立即停止；Ctrl-C 停止；结束时回起点并断使能
"""

import argparse
import random
import sys
import time

from piper_sdk import C_PiperInterface

RATE_HZ = 50
SPEED_PCT = 15
MAX_AMP = 8.0
STEP_S = 1.2


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--can", default="can0")
    ap.add_argument("--amp", type=float, default=4.0, help="每个关节最大偏移，±%s 度以内" % MAX_AMP)
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--step", type=float, default=STEP_S)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--confirm", action="store_true")
    args = ap.parse_args(argv)

    if args.amp <= 0 or args.amp > MAX_AMP:
        print("幅度要在 0 到 %.0f 度之间" % MAX_AMP)
        return 2
    if args.cycles < 1 or args.cycles > 10:
        print("组数 1-10")
        return 2
    if args.seed is not None:
        random.seed(args.seed)

    p = C_PiperInterface(args.can)
    p.ConnectPort()
    time.sleep(1.0)

    def joints():
        js = p.GetArmJointMsgs().joint_state
        return [getattr(js, "joint_%d" % i) / 1000.0 for i in range(1, 7)]

    def err_code():
        try:
            return p.GetArmStatus().arm_status.err_code
        except Exception:  # noqa: BLE001
            return None

    base = joints()
    print("基准姿态:", "  ".join("J%d=%.2f" % (i + 1, v) for i, v in enumerate(base)))
    plan = []
    for _ in range(args.cycles):
        tgt = [base[i] + random.uniform(-args.amp, args.amp) for i in range(6)]
        plan.append(tgt)
    for k, tgt in enumerate(plan):
        print("  第%d组目标: %s" % (k + 1, "  ".join(
            "J%d=%+.1f" % (i + 1, tgt[i] - base[i]) for i in range(6))))
    print("幅度 ±%.0f°、%d 组、每组 %.1f 秒、%d%% 速度，结束回基准并断使能"
          % (args.amp, args.cycles, args.step, SPEED_PCT))

    if not args.confirm:
        print("\n这是计划，未执行。确认四周清空后加 --confirm。")
        p.DisconnectPort()
        return 0

    code = err_code()
    if code not in (0, None):
        print("起始报错码 %s，先别动" % code)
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
        p.DisconnectPort()
        return 4

    time.sleep(0.3)
    base = joints()          # 使能后可能下沉，重取基准

    try:
        p.ModeCtrl(0x01, 0x01, SPEED_PCT, 0x00)
        time.sleep(0.2)
        cur = joints()
        for k, tgt in enumerate(plan):
            steps = max(1, int(args.step * RATE_HZ))
            for s in range(steps + 1):
                r = s / float(steps)
                r = r * r * (3 - 2 * r)
                pose = [cur[i] + (tgt[i] - cur[i]) * r for i in range(6)]
                p.JointCtrl(*[int(round(v * 1000)) for v in pose])
                time.sleep(1.0 / RATE_HZ)
                c = err_code()
                if c not in (0, None):
                    raise RuntimeError("运动报错 err_code=%s" % c)
            time.sleep(0.2)
            cur = joints()
            print("第%d组到位: %s" % (k + 1, "  ".join(
                "J%d=%.1f" % (i + 1, cur[i]) for i in range(6))))
        print("回基准…")
        steps = max(1, int(args.step * RATE_HZ))
        cur = joints()
        for s in range(steps + 1):
            r = s / float(steps)
            r = r * r * (3 - 2 * r)
            pose = [cur[i] + (base[i] - cur[i]) * r for i in range(6)]
            p.JointCtrl(*[int(round(v * 1000)) for v in pose])
            time.sleep(1.0 / RATE_HZ)
        time.sleep(0.2)
        print("结束姿态:", "  ".join("J%d=%.2f" % (i + 1, v)
                                  for i, v in enumerate(joints())))
    except KeyboardInterrupt:
        print("Ctrl-C，立即停止")
    except Exception as exc:  # noqa: BLE001
        print("异常停止:", exc)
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
