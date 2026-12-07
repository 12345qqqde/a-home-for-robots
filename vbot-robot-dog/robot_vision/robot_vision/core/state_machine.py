"""任务状态机：把"识别→扫描→抓取→复核→放置"写成显式迁移表。

每个状态只做一件事，迁移条件写在表里而不是散落在 if-else 中，
调试时打印 snapshot 就能看出卡在哪一步、为什么。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional, Tuple

import time


class State(str, Enum):
    IDLE = "IDLE"
    AUTHENTICATING = "AUTHENTICATING"
    SCANNING = "SCANNING"
    SELECTING = "SELECTING"
    APPROACHING = "APPROACHING"
    GRASPING = "GRASPING"
    VERIFYING = "VERIFYING"
    PLACING = "PLACING"
    DONE = "DONE"
    FAULT = "FAULT"


class Event(str, Enum):
    START = "START"
    AUTHORIZED = "AUTHORIZED"
    UNAUTHORIZED = "UNAUTHORIZED"
    BLOCK_FOUND = "BLOCK_FOUND"
    NO_BLOCK = "NO_BLOCK"
    GRASP_SELECTED = "GRASP_SELECTED"
    NO_GRASP = "NO_GRASP"
    REACHED = "REACHED"
    UNREACHABLE = "UNREACHABLE"
    GRASP_CLOSED = "GRASP_CLOSED"
    GRASP_FAILED = "GRASP_FAILED"
    HOLD_CONFIRMED = "HOLD_CONFIRMED"
    HOLD_LOST = "HOLD_LOST"
    PLACED = "PLACED"
    ABORT = "ABORT"
    RESET = "RESET"


# (当前状态, 事件) -> 下一状态
TRANSITIONS: Dict[Tuple[State, Event], State] = {
    (State.IDLE, Event.START): State.AUTHENTICATING,
    (State.AUTHENTICATING, Event.AUTHORIZED): State.SCANNING,
    (State.AUTHENTICATING, Event.UNAUTHORIZED): State.FAULT,
    (State.SCANNING, Event.BLOCK_FOUND): State.SELECTING,
    (State.SCANNING, Event.NO_BLOCK): State.SCANNING,
    (State.SELECTING, Event.GRASP_SELECTED): State.APPROACHING,
    (State.SELECTING, Event.NO_GRASP): State.SCANNING,
    (State.APPROACHING, Event.REACHED): State.GRASPING,
    (State.APPROACHING, Event.UNREACHABLE): State.SELECTING,
    (State.GRASPING, Event.GRASP_CLOSED): State.VERIFYING,
    (State.GRASPING, Event.GRASP_FAILED): State.SELECTING,
    (State.VERIFYING, Event.HOLD_CONFIRMED): State.PLACING,
    (State.VERIFYING, Event.HOLD_LOST): State.SCANNING,
    (State.PLACING, Event.PLACED): State.DONE,
}

# 任何状态收到 ABORT 都进 FAULT，FAULT 收到 RESET 回 IDLE
for _s in State:
    TRANSITIONS.setdefault((_s, Event.ABORT), State.FAULT)
TRANSITIONS[(State.FAULT, Event.RESET)] = State.IDLE
TRANSITIONS[(State.DONE, Event.RESET)] = State.IDLE
TRANSITIONS[(State.DONE, Event.START)] = State.AUTHENTICATING


@dataclass
class Snapshot:
    state: State
    target_class: Optional[str]
    attempt: int
    message: str
    stamp: float
    history: Tuple[str, ...] = field(default_factory=tuple)


class MissionMachine:
    """状态机本体，只依赖 State/Event，不依赖 ROS。"""

    def __init__(self) -> None:
        self.state = State.IDLE
        self.target_class: Optional[str] = None
        self.attempt = 0
        self.message = "就绪"
        self._history: list[str] = []

    def transition(self, event: Event, message: str = "") -> Optional[State]:
        """按迁移表推进；非法迁移返回 None 并记录原因。"""
        key = (self.state, event)
        nxt = TRANSITIONS.get(key)
        if nxt is None:
            self.message = f"非法迁移: {self.state.value} + {event.value}"
            self._history.append(self.message)
            return None

        self.state = nxt
        if message:
            self.message = message
        self._history.append(f"{key[0].value} --{event.value}--> {nxt.value}")

        if event in (Event.NO_BLOCK, Event.GRASP_FAILED, Event.HOLD_LOST):
            self.attempt += 1
        if event in (Event.START, Event.RESET):
            self.attempt = 0
        return nxt

    @property
    def terminal(self) -> bool:
        return self.state in (State.DONE, State.FAULT)

    def snapshot(self) -> Snapshot:
        return Snapshot(
            state=self.state,
            target_class=self.target_class,
            attempt=self.attempt,
            message=self.message,
            stamp=time.time(),
            history=tuple(self._history[-20:]),
        )

    def reset(self) -> None:
        self.state = State.IDLE
        self.target_class = None
        self.attempt = 0
        self.message = "就绪"
        self._history.clear()
