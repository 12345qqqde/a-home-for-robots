"""视觉跟随 + 避障。

人体检测跑在 BPU 上（yolo11n_detect_nashp），不需要训练。
避障用深度图或激光扫描分扇区判断。
"""
from .avoidance import AvoidancePolicy, AvoidConfig, AvoidDecision, ObstacleField, SECTORS
from .follower import CmdVel, FollowConfig, FollowController

__all__ = [
    "FollowController", "FollowConfig", "CmdVel",
    "AvoidancePolicy", "AvoidConfig", "AvoidDecision", "ObstacleField", "SECTORS",
]
