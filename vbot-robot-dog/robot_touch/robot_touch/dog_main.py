"""机械狗触摸交互主程序：电子皮肤 → 误触过滤 → 决策 → 真实表情/动作。

这是完整的真实硬件链路：
    皮肤读数（位置+压力）
        → SkinFilter（过滤噪声、区分误触/按压/抚摸/长按）
        → 决策（部位 + 方式 → 表情 + 动作）
        → DogEmotion / DogMotion（真实 Aorta 服务调用）

用法：
    # 模拟皮肤（开发调试，不需要硬件）
    python3 -m robot_touch.dog_main --source sim

    # 串口皮肤
    python3 -m robot_touch.dog_main --source serial --port /dev/ttyS1 --fmt json

    # I2C 压力阵列
    python3 -m robot_touch.dog_main --source i2c --bus 1 --addr 0x2A

    # 只看决策不驱动硬件
    python3 -m robot_touch.dog_main --source sim --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Dict, Optional

from .skin import FilterConfig, SkinFilter, SkinReading, make_source

# 触摸方式 -> 动作
KIND_ACTION: Dict[str, str] = {
    "press": "nod",
    "long_press": "crouch",
    "hard_press": "wiggle",
    "stroke": "wave",
    "double": "nod",
}

# 部位 -> 动作（覆盖方式默认）
ZONE_ACTION: Dict[str, str] = {
    "butt": "wiggle",
}


def decide(evt: Dict) -> Dict:
    """决策：触摸事件 -> 表情 + 动作。

    规则：
      * 误触已被 SkinFilter 过滤掉，到这里的都是有效触摸
      * 部位决定表情（用机械狗预置的触摸表情）
      * 触摸方式决定动作（长按蹲下、用力按摇摆、抚摸挥手）
    """
    kind = evt["type"]
    zone = evt["zone"]

    if kind == "touch_start":
        # 刚碰到：先不动，等看清是按还是摸
        return {"emotion": None, "action": None, "reason": f"{zone} 接触"}

    if kind == "touch_end":
        return {"emotion": None, "action": None, "reason": f"{zone} 离开"}

    action = ZONE_ACTION.get(zone) or KIND_ACTION.get(kind)
    return {
        "emotion": zone,          # 由执行器按部位选具体表情
        "kind": kind,
        "action": action,
        "reason": f"{zone} {kind} (压力 {evt['pressure']:.2f}, {evt['duration']:.2f}s)",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="机械狗触摸交互")
    ap.add_argument("--source", default="sim", choices=["sim", "serial", "i2c"])
    ap.add_argument("--port", default="/dev/ttyS1", help="串口设备")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--fmt", default="json", choices=["json", "csv"])
    ap.add_argument("--bus", type=int, default=1)
    ap.add_argument("--addr", type=lambda x: int(x, 0), default=0x2A)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--duration", type=float, default=0, help="跑多久（秒），0=不限")
    ap.add_argument("--dry-run", action="store_true", help="只打印决策，不驱动机械狗")
    ap.add_argument("--no-motion", action="store_true", help="只切表情，不做动作")
    ap.add_argument("--json", default=None, help="把事件记录写到这个文件")
    # 过滤阈值
    ap.add_argument("--min-pressure", type=float, default=0.12, help="低于此压力视为噪声")
    ap.add_argument("--press-thres", type=float, default=0.35, help="判定为按压的力度")
    ap.add_argument("--hard-thres", type=float, default=0.70, help="判定为用力按的力度")
    args = ap.parse_args()

    print("=" * 70)
    print("机械狗触摸交互（真实硬件链路）")
    print("=" * 70)

    # ---- 数据源 ----
    if args.source == "sim":
        src = make_source("sim", seed=args.seed)
    elif args.source == "serial":
        src = make_source("serial", port=args.port, baud=args.baud, fmt=args.fmt)
    else:
        src = make_source("i2c", bus=args.bus, addr=args.addr)
    print(f"[skin] 数据源: {args.source}", flush=True)

    # ---- 过滤器 ----
    flt = SkinFilter(FilterConfig(
        min_pressure=args.min_pressure,
        press_threshold=args.press_thres,
        hard_press_threshold=args.hard_thres,
    ))
    print(f"[filter] 噪声门限 {args.min_pressure} / 按压 {args.press_thres} / 用力 {args.hard_thres}", flush=True)

    # ---- 执行器 ----
    emotion = motion = None
    if not args.dry_run:
        try:
            from .dog_actuator import DogConfig, DogEmotion, DogMotion

            cfg = DogConfig()
            emotion = DogEmotion(cfg)
            motion = None if args.no_motion else DogMotion(cfg)
            sup = emotion.supported()
            print(f"[emotion] 表情服务就绪，支持 {len(sup)} 种", flush=True)
            if motion:
                print("[motion] 运动服务就绪", flush=True)
        except Exception as e:
            print(f"[actuator] 初始化失败，改为 dry-run: {type(e).__name__}: {e}", flush=True)
            emotion = motion = None
    else:
        print("[actuator] dry-run 模式，不驱动硬件", flush=True)

    print("-" * 70, flush=True)

    records = []
    t0 = time.time()
    n_read = n_evt = n_filtered = 0
    last_evt_at = 0.0

    try:
        while True:
            if args.duration > 0 and time.time() - t0 > args.duration:
                break
            r = src.read()
            if r is None:
                continue
            n_read += 1

            evt = flt.feed(r)
            if evt is None:
                continue
            n_evt += 1

            tag = {
                "touch_start": "接触", "touch_end": "离开",
                "press": "按压", "hard_press": "用力按",
                "long_press": "长按", "stroke": "抚摸", "double": "连触",
            }.get(evt["type"], evt["type"])
            print(f"[{time.strftime('%H:%M:%S')}] {evt['zone']:<9} {tag:<6} "
                  f"压力 {evt['pressure']:.2f} 位置 ({evt['x']:+.3f},{evt['y']:+.3f}) "
                  f"{evt['duration']:.2f}s", flush=True)

            d = decide(evt)
            if d["emotion"] is None and d["action"] is None:
                continue

            print(f"    → {d['reason']}", flush=True)
            records.append({**evt, "decision": d})

            # 表情
            if emotion is not None and d["emotion"]:
                emotion.play_for_zone(d["emotion"], d.get("kind", "press"))
            elif d["emotion"]:
                print(f"    [dry] 表情 {d['emotion']}/{d.get('kind')}", flush=True)

            # 动作
            if motion is not None and d["action"]:
                motion.execute(d["action"])
            elif d["action"]:
                print(f"    [dry] 动作 {d['action']}", flush=True)

    except KeyboardInterrupt:
        print("\n[main] 中断", flush=True)
    finally:
        src.close()
        if motion is not None:
            motion.stop()

    elapsed = time.time() - t0
    print("-" * 70)
    print(f"读数 {n_read} 帧 → 有效事件 {n_evt} 个（过滤掉 {n_read - n_evt} 帧噪声/持续读数）", flush=True)
    print(f"耗时 {elapsed:.1f}s，事件率 {n_evt/max(elapsed,1e-6):.2f}/s", flush=True)

    if args.json and records:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False, indent=2)
        print(f"[main] {len(records)} 条记录写入 {args.json}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
