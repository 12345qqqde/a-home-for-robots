"""电子皮肤模拟器：产生触摸事件，替代真实传感器。

真机接上电子皮肤后，把这个模块换成 `Hobot.GPIO` 中断即可，
上层的 `TouchEvent` / `TouchPattern` 契约保持不变。

模拟模式（默认）：
  * `auto`    —— 按脚本自动产生一组触摸事件，用于无人值守演示
  * `random`  —— 随机产生
  * `stdin`   —— 从键盘读输入，调试用（SSH 里直接敲）

用法：
  python3 -m robot_touch.sim_sensor --mode auto
  python3 -m robot_touch.sim_sensor --mode stdin
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Iterator, List, Optional

from .events import TouchEvent, TouchKind


@dataclass
class SimConfig:
    mode: str = "auto"                 # auto | random | stdin
    seed: Optional[int] = None
    # auto 模式的脚本：(等待秒, 通道, 按住秒)
    # 等待秒是「距离上一次触摸结束」的间隔，连触要控制在 double_window 内。
    script: List[tuple] = field(
        default_factory=lambda: [
            (1.5, 0, 0.12),   # 轻触头部 -> happy + nod
            (2.0, 0, 0.12),   # 再轻触 -> 冷却期内只换表情
            (2.0, 1, 1.60),   # 长按背部 -> shy + crouch
            (2.5, 0, 0.10),   # 轻触头部
            (0.25, 0, 0.10),  # 连触（间隔 < 0.35s）-> surprised，不动
            (2.5, 2, 0.30),   # 摸手 -> curious + wave
            (3.0, 1, 1.60),   # 再长按 -> shy + crouch
            (2.5, 3, 0.20),   # 摸肚子 -> surprised + wiggle
        ]
    )
    random_interval: tuple = (1.2, 3.0)
    random_hold: tuple = (0.08, 0.25)
    long_hold: float = 1.5             # 超过这个时长算长按
    channels: int = 4                  # 模拟的触摸通道数


class SimulatedSkin:
    """把「按下/松开」翻译成 TouchEvent。

    真实传感器只需要实现 `_on_edge(channel, pressed)`，
    其余的模式识别逻辑可以复用。
    """

    def __init__(self, config: Optional[SimConfig] = None,
                 on_event: Optional[Callable[[TouchEvent], None]] = None) -> None:
        self.config = config or SimConfig()
        self.on_event = on_event
        self._rng = random.Random(self.config.seed)
        self._running = False
        self._press_at: dict = {}

    # ------------------------------------------------------------------ 事件

    def _emit(self, channel: int, pressed: bool, hold: float = 0.0) -> None:
        now = time.time()
        if pressed:
            self._press_at[channel] = now
            kind = TouchKind.PRESS
        else:
            start = self._press_at.pop(channel, now - hold)
            held = max(now - start, hold)
            kind = TouchKind.LONG_PRESS if held >= self.config.long_hold else TouchKind.RELEASE
        evt = TouchEvent(channel=channel, kind=kind, stamp=now, hold=hold or (now - self._press_at.get(channel, now)))
        if self.on_event:
            self.on_event(evt)

    # ------------------------------------------------------------------ 驱动

    def _iter_auto(self) -> Iterator[tuple]:
        while self._running:
            for wait, channel, hold in self.config.script:
                if not self._running:
                    return
                time.sleep(wait)
                yield channel, hold

    def _iter_random(self) -> Iterator[tuple]:
        while self._running:
            time.sleep(self._rng.uniform(*self.config.random_interval))
            channel = self._rng.randrange(self.config.channels)
            # 20% 概率长按
            if self._rng.random() < 0.2:
                hold = self.config.long_hold + 0.3
            else:
                hold = self._rng.uniform(*self.config.random_hold)
            yield channel, hold

    def _iter_stdin(self) -> Iterator[tuple]:
        print("输入格式：<通道> <按住秒数>，例如 `0 0.1` 或 `1 1.6`；q 退出", flush=True)
        while self._running:
            try:
                line = input("touch> ").strip()
            except (EOFError, KeyboardInterrupt):
                return
            if not line:
                continue
            if line.lower() in ("q", "quit", "exit"):
                return
            parts = line.split()
            try:
                channel = int(parts[0])
                hold = float(parts[1]) if len(parts) > 1 else 0.12
            except (ValueError, IndexError):
                print("  格式错误，需要 `通道 按住秒数`", flush=True)
                continue
            yield channel, hold

    def run(self) -> None:
        """阻塞运行，直到 stop() 或输入结束。"""
        self._running = True
        it = {"auto": self._iter_auto, "random": self._iter_random, "stdin": self._iter_stdin}[
            self.config.mode
        ]()
        try:
            for channel, hold in it:
                if not self._running:
                    break
                self._emit(channel, pressed=True)
                time.sleep(hold)
                self._emit(channel, pressed=False, hold=hold)
        finally:
            self._running = False

    def stop(self) -> None:
        self._running = False


def main() -> int:
    ap = argparse.ArgumentParser(description="电子皮肤模拟器")
    ap.add_argument("--mode", default="auto", choices=["auto", "random", "stdin"])
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

    from .events import describe

    skin = SimulatedSkin(SimConfig(mode=args.mode, seed=args.seed), on_event=describe)
    try:
        skin.run()
    except KeyboardInterrupt:
        skin.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
