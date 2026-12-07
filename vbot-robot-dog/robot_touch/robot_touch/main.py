"""主程序：模拟电子皮肤 → 决策 → 表情显示 + 动作执行。

一天能跑通的最小闭环。传感器是模拟的，但**决策、显示、动作的代码是真的**，
接上真实电子皮肤只需要换掉 `--mode` 和传感器实现。

用法：
  python3 -m robot_touch.main                      # 全屏，自动脚本
  python3 -m robot_touch.main --mode stdin         # 键盘敲触摸事件
  python3 -m robot_touch.main --windowed           # 窗口模式
  python3 -m robot_touch.main --no-display         # 无屏幕，只看日志
  python3 -m robot_touch.main --real-gpio 3        # 接真实 GPIO（BOARD 编码）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from typing import Optional

from .brain import Decision, TouchBrain
from .events import TouchEvent, TouchKind, describe
from .motion import MotionConfig, MotionExecutor
from .sim_sensor import SimConfig, SimulatedSkin


def _log_decision(d: Decision) -> None:
    parts = []
    if d.emotion:
        parts.append(f"表情→{d.emotion}")
    if d.action:
        parts.append(f"动作→{d.action}")
    print(f"    决策: {' '.join(parts) or '(无)'}   [{d.reason}]", flush=True)


class RealGpioSkin:
    """真实 GPIO 触摸输入（接上电子皮肤后用这个）。

    和 SimulatedSkin 暴露同样的 `run()` 接口，主程序不用改。
    """

    def __init__(self, pins, long_hold: float = 1.5, on_event=None) -> None:
        import Hobot.GPIO as GPIO  # 板端才有

        self.GPIO = GPIO
        self.pins = pins
        self.long_hold = long_hold
        self.on_event = on_event
        self._press_at = {}
        self._running = True

        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(list(pins.values()), GPIO.IN)

    def _edge(self, pin: int, channel: int) -> None:
        GPIO = self.GPIO
        pressed = GPIO.input(pin) == GPIO.HIGH
        now = time.time()
        if pressed:
            self._press_at[channel] = now
            evt = TouchEvent(channel=channel, kind=TouchKind.PRESS, stamp=now)
        else:
            start = self._press_at.pop(channel, now)
            held = now - start
            kind = TouchKind.LONG_PRESS if held >= self.long_hold else TouchKind.RELEASE
            evt = TouchEvent(channel=channel, kind=kind, stamp=now, hold=held)
        if self.on_event:
            self.on_event(evt)

    def run(self) -> None:
        GPIO = self.GPIO
        for channel, pin in self.pins.items():
            GPIO.add_event_detect(
                pin, GPIO.BOTH,
                callback=lambda p, ch=channel: self._edge(p, ch),
                bouncetime=180,
            )
        print(f"[gpio] 已监听 BOARD 引脚: {self.pins}", flush=True)
        try:
            while self._running:
                time.sleep(0.5)
        finally:
            GPIO.cleanup()

    def stop(self) -> None:
        self._running = False


def main() -> int:
    ap = argparse.ArgumentParser(description="电子皮肤交互闭环")
    ap.add_argument("--mode", default="auto", choices=["auto", "random", "stdin"],
                    help="模拟传感器的驱动方式")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--real-gpio", type=int, nargs="*", default=None, metavar="PIN",
                    help="改用真实 GPIO，参数是 BOARD 编码的引脚号，顺序对应通道 0/1/2...")
    ap.add_argument("--windowed", action="store_true", help="表情窗口不全屏")
    ap.add_argument("--no-display", action="store_true", help="不显示表情，只打印")
    ap.add_argument("--no-motion", action="store_true", help="不执行动作")
    ap.add_argument("--json", type=str, default=None, help="把决策记录写到这个文件")
    args = ap.parse_args()

    print("=" * 62)
    print("电子皮肤交互闭环")
    print("=" * 62)

    # ---- 表情显示（可选）----
    display = None
    if not args.no_display:
        try:
            from .emotion_display import EmotionWindow

            display = EmotionWindow(fullscreen=not args.windowed)
            t = threading.Thread(target=display.run, daemon=True)
            t.start()
            time.sleep(0.6)  # 等窗口起来
            print("[display] 表情窗口已启动", flush=True)
        except Exception as e:
            print(f"[display] 启动失败，改为纯日志模式: {e}", flush=True)
            display = None
    else:
        print("[display] 已关闭（--no-display）", flush=True)

    # ---- 动作执行（可选）----
    motion = None
    if not args.no_motion:
        motion = MotionExecutor(MotionConfig(simulate=True))
        print("[motion] 动作执行器（模拟模式）已启动", flush=True)

    # ---- 决策 ----
    records = []
    brain = TouchBrain()

    def on_decision(d: Decision) -> None:
        _log_decision(d)
        records.append(d.to_dict())
        if display is not None and d.emotion:
            display.set_emotion(d.emotion)
        if motion is not None and d.action:
            # 动作可能耗时较久，放后台线程，避免阻塞触摸响应
            threading.Thread(target=motion.execute, args=(d.action,), daemon=True).start()

    brain.on_decision = on_decision

    def on_touch(evt: TouchEvent) -> None:
        describe(evt)
        brain.decide(evt)

    # ---- 传感器 ----
    if args.real_gpio:
        pins = {i: p for i, p in enumerate(args.real_gpio)}
        skin = RealGpioSkin(pins, on_event=on_touch)
        print(f"[sensor] 真实 GPIO 模式，引脚 {pins}", flush=True)
    else:
        skin = SimulatedSkin(SimConfig(mode=args.mode, seed=args.seed), on_event=on_touch)
        print(f"[sensor] 模拟模式: {args.mode}", flush=True)

    print("-" * 62, flush=True)
    try:
        skin.run()
    except KeyboardInterrupt:
        print("\n[main] 收到中断，停止", flush=True)
        skin.stop()

    if args.json and records:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False, indent=2)
        print(f"\n[main] {len(records)} 条决策已写入 {args.json}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
