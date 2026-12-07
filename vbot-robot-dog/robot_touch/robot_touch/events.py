"""触摸事件的数据契约。

上层（表情、动作）只依赖这里的类型，不关心信号是模拟的还是真实 GPIO。
这样把模拟器换成真实电子皮肤时，下游代码一行都不用改。
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class TouchKind(str, Enum):
    """一次触摸的语义分类。"""

    PRESS = "press"            # 刚按下
    RELEASE = "release"        # 短按后松开
    LONG_PRESS = "long_press"  # 长按后松开（触发蹲下这类持续动作）
    DOUBLE = "double"          # 连触（300ms 内两次）


# 触摸通道的语义名。真实硬件接线确定后改这里即可。
CHANNEL_NAMES = {
    0: "head",    # 头部
    1: "back",    # 背部
    2: "hand",    # 手
    3: "belly",   # 肚子
}


@dataclass
class TouchEvent:
    """一次触摸事件。"""

    channel: int
    kind: TouchKind
    stamp: float
    hold: float = 0.0  # 按住了多久（秒）

    @property
    def zone(self) -> str:
        return CHANNEL_NAMES.get(self.channel, f"ch{self.channel}")

    def to_dict(self) -> dict:
        return {
            "channel": self.channel,
            "zone": self.zone,
            "kind": self.kind.value,
            "stamp": round(self.stamp, 3),
            "hold": round(self.hold, 3),
        }


def describe(evt: TouchEvent) -> None:
    """打印事件，调试用。"""
    tag = {
        TouchKind.PRESS: "按下",
        TouchKind.RELEASE: "松开",
        TouchKind.LONG_PRESS: "长按",
        TouchKind.DOUBLE: "连触",
    }[evt.kind]
    hold = f"  按住 {evt.hold:.2f}s" if evt.hold > 0 else ""
    print(f"[{time.strftime('%H:%M:%S')}] {evt.zone:<6} {tag}{hold}", flush=True)
