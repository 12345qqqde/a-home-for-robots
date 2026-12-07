"""置信度级联：把"低于阈值就报错"改成"分级降级"。

设计意图
--------
开源方案通常各模块独立卡阈值，一次误检就整体停摆。
这里把置信度当作一等公民在模块间传递，按区间决定动作：
高置信直接执行，中等置信重拍一次，低置信换视角或换抓取点，
连续失败累计到上限才中止。系统因此不会因为单帧抖动而崩。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict


class Action(str, Enum):
    EXECUTE = "execute"  # 直接执行
    RETRY_CAPTURE = "retry_capture"  # 重拍一次再判断
    CHANGE_VIEW = "change_view"  # 换观测视角
    CHANGE_GRASP = "change_grasp"  # 换抓取点/抓取姿态
    ABORT = "abort"  # 中止本轮


@dataclass(frozen=True)
class Policy:
    """三档阈值，从高到低依次放宽。"""

    execute: float = 0.70
    retry_capture: float = 0.50
    change_view: float = 0.30
    abort_after_retries: int = 3

    def __post_init__(self) -> None:
        if not (self.execute >= self.retry_capture >= self.change_view >= 0.0):
            raise ValueError("policy thresholds must be non-increasing and non-negative")


@dataclass(frozen=True)
class Decision:
    action: Action
    confidence: float
    reason: str

    @property
    def ok(self) -> bool:
        return self.action is Action.EXECUTE


def classify(confidence: float, policy: Policy) -> Decision:
    """单次置信度 → 动作。纯函数，不记忆状态。"""
    c = float(confidence)
    if c >= policy.execute:
        return Decision(Action.EXECUTE, c, "置信度满足执行条件")
    if c >= policy.retry_capture:
        return Decision(Action.RETRY_CAPTURE, c, "置信度中等，重拍一次")
    if c >= policy.change_view:
        return Decision(Action.CHANGE_VIEW, c, "置信度偏低，建议换视角")
    return Decision(Action.ABORT, c, "置信度过低，本轮中止")


class Cascade:
    """带记忆的级联决策器：按阶段累计重试，超限升级为中止。"""

    def __init__(self, policy: Policy | None = None) -> None:
        self.policy = policy or Policy()
        self._retries: Dict[str, int] = {}
        self._last_conf: Dict[str, float] = {}

    def evaluate(self, confidence: float, stage: str) -> Decision:
        """对某个阶段做一次评估，阶段名独立计数。"""
        decision = classify(confidence, self.policy)
        self._last_conf[stage] = float(confidence)

        if decision.action is Action.EXECUTE:
            self._retries[stage] = 0
            return decision

        if decision.action is Action.ABORT:
            return decision

        # 中低置信度先按重试处理，重试次数超限才升级
        n = self._retries.get(stage, 0) + 1
        self._retries[stage] = n
        if n >= self.policy.abort_after_retries:
            return Decision(Action.ABORT, float(confidence), f"{stage} 连续 {n} 次未达阈值")
        return decision

    def retries(self, stage: str) -> int:
        return self._retries.get(stage, 0)

    def reset(self, stage: str | None = None) -> None:
        if stage is None:
            self._retries.clear()
            self._last_conf.clear()
        else:
            self._retries.pop(stage, None)
            self._last_conf.pop(stage, None)

    def snapshot(self) -> Dict[str, int]:
        return dict(self._retries)
