"""决策状态机：把触摸事件翻译成表情和动作。

这是整个交互的核心。规则写在这里，改行为只需要改这个文件，
不用碰传感器、显示或运动控制。

设计要点：
  * 表情和动作分离决策——同一类触摸既换表情也触发动作
  * 动作有冷却时间，避免连触时反复蹲起
  * 全部是规则，没有模型，不需要训练
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from .events import TouchEvent, TouchKind


@dataclass
class Decision:
    """一次决策的输出。"""

    emotion: Optional[str] = None      # 要切到哪个表情
    action: Optional[str] = None       # 要执行哪个动作
    reason: str = ""                   # 人类可读的原因
    zone: str = ""
    stamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "emotion": self.emotion,
            "action": self.action,
            "reason": self.reason,
            "zone": self.zone,
            "stamp": round(self.stamp, 3),
        }


@dataclass
class Policy:
    """可调参数。"""

    # 不同部位被摸时的表情
    emotion_by_zone: Dict[str, str] = field(
        default_factory=lambda: {
            "head": "happy",
            "back": "relaxed",
            "hand": "curious",
            "belly": "surprised",
        }
    )
    # 触摸方式覆盖部位默认表情
    emotion_override: Dict[TouchKind, str] = field(
        default_factory=lambda: {
            TouchKind.LONG_PRESS: "shy",
            TouchKind.DOUBLE: "surprised",
        }
    )
    # 动作触发表
    action_by_zone: Dict[str, str] = field(
        default_factory=lambda: {
            "head": "nod",
            "back": "crouch",
            "hand": "wave",
            "belly": "wiggle",
        }
    )
    long_press_action: str = "crouch"
    # 冷却（秒）：同一动作两次触发之间的最小间隔
    action_cooldown: float = 2.0
    # 表情最短保持时间，避免抖动导致的闪烁
    emotion_min_hold: float = 0.6
    # 连触判定窗口
    double_window: float = 0.35


class TouchBrain:
    """把触摸事件变成决策。"""

    def __init__(
        self,
        policy: Optional[Policy] = None,
        on_decision: Optional[Callable[[Decision], None]] = None,
    ) -> None:
        self.policy = policy or Policy()
        self.on_decision = on_decision
        self._last_action_at: Dict[str, float] = {}
        self._last_touch_at: Dict[int, float] = {}
        self._last_emotion_at = 0.0
        self.current_emotion = "neutral"
        self.current_action = "stand"

    # ------------------------------------------------------------------ 决策

    def decide(self, evt: TouchEvent) -> Optional[Decision]:
        """处理一个触摸事件，返回决策（可能是 None）。"""
        p = self.policy
        zone = evt.zone

        # 连触检测：同通道相邻两次「松开」的间隔在窗口内。
        # 注意是松开到松开，不是按下到按下——真人连触时按下时刻反而可能间隔较长。
        kind = evt.kind
        if kind == TouchKind.RELEASE:
            prev = self._last_touch_at.get(evt.channel)
            if prev is not None and evt.stamp - prev <= p.double_window:
                kind = TouchKind.DOUBLE
                # 连触后清空，避免第三次触摸又被判成连触
                self._last_touch_at.pop(evt.channel, None)
            else:
                self._last_touch_at[evt.channel] = evt.stamp

        # PRESS 不做决策，等松开才知道按了多久
        if kind == TouchKind.PRESS:
            return None

        # ---- 表情 ----
        emotion = p.emotion_override.get(kind) or p.emotion_by_zone.get(zone, "happy")
        # ---- 动作 ----
        if kind == TouchKind.LONG_PRESS:
            action = p.long_press_action
        elif kind == TouchKind.DOUBLE:
            action = None  # 连触只换表情，不动
        else:
            action = p.action_by_zone.get(zone)

        # ---- 冷却 ----
        now = evt.stamp
        if action is not None:
            last = self._last_action_at.get(action)
            if last is not None and now - last < p.action_cooldown:
                action = None
            else:
                self._last_action_at[action] = now

        # 表情也做最小保持
        if emotion == self.current_emotion and now - self._last_emotion_at < p.emotion_min_hold:
            emotion = None
        elif emotion is not None:
            self._last_emotion_at = now
            self.current_emotion = emotion

        if action is not None:
            self.current_action = action

        if emotion is None and action is None:
            return None

        reason = {
            TouchKind.RELEASE: f"{zone} 轻触",
            TouchKind.LONG_PRESS: f"{zone} 长按 {evt.hold:.1f}s",
            TouchKind.DOUBLE: f"{zone} 连触",
        }.get(kind, kind.value)

        d = Decision(emotion=emotion, action=action, reason=reason, zone=zone, stamp=now)
        if self.on_decision:
            self.on_decision(d)
        return d

    def reset(self) -> None:
        self._last_action_at.clear()
        self._last_touch_at.clear()
        self.current_emotion = "neutral"
        self.current_action = "stand"


def main() -> int:
    """独立跑决策器，配合模拟器看效果。"""
    import argparse

    from .events import describe
    from .sim_sensor import SimConfig, SimulatedSkin

    ap = argparse.ArgumentParser(description="触摸决策器")
    ap.add_argument("--mode", default="auto", choices=["auto", "random", "stdin"])
    ap.add_argument("--seed", type=int, default=None)
    args = ap.parse_args()

    def show(d: Decision) -> None:
        parts = []
        if d.emotion:
            parts.append(f"表情→{d.emotion}")
        if d.action:
            parts.append(f"动作→{d.action}")
        print(f"    决策: {' '.join(parts) or '(无)'}  [{d.reason}]", flush=True)

    brain = TouchBrain(on_decision=show)
    skin = SimulatedSkin(
        SimConfig(mode=args.mode, seed=args.seed),
        on_event=lambda e: (describe(e), brain.decide(e)),
    )
    try:
        skin.run()
    except KeyboardInterrupt:
        skin.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
