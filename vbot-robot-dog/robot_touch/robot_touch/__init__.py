"""电子皮肤交互：触摸信号 → 决策 → 表情 + 动作。

传感器层可替换（模拟 / 真实 GPIO），上层决策与输出不变。
"""
from .brain import Decision, Policy, TouchBrain
from .events import CHANNEL_NAMES, TouchEvent, TouchKind
from .motion import ACTIONS, JOINT_POSE, MotionConfig, MotionExecutor
from .sim_sensor import SimConfig, SimulatedSkin

__all__ = [
    "TouchEvent", "TouchKind", "CHANNEL_NAMES",
    "TouchBrain", "Decision", "Policy",
    "MotionExecutor", "MotionConfig", "ACTIONS", "JOINT_POSE",
    "SimulatedSkin", "SimConfig",
]
