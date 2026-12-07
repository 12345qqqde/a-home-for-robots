"""RoboRSI agent_loop 契约（与 roborsi/embodied/agent_loop/env.py 一致）。

Roles 不直接碰机器人：Engineer 调 skills，skills 通过 backend 给的 Env 操作设备。
接入真机只需实现 Env + Backend + 一组 base skills。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

_REGISTRY: Dict[str, Any] = {}


@dataclass
class Observation:
    """采集到的观测。

    images: HWC uint8 RGB，按相机名索引
    state:  本体感觉（关节/位姿等），只放相机+编码器真能测到的东西
    extras: 附加信息（例如给 Planner 的 instruction）
    """

    images: Dict[str, np.ndarray] = field(default_factory=dict)
    state: Dict[str, Any] = field(default_factory=dict)
    extras: Dict[str, Any] = field(default_factory=dict)


class Env:
    """环境接口。"""

    backend_name: str = ""

    def reset(self, seed: int) -> Observation:
        raise NotImplementedError

    def take_snapshot(self) -> Observation:
        raise NotImplementedError

    def check_success(self):
        """真机返回 None（无 ground-truth 判据）。"""
        return None

    def close(self) -> None:
        raise NotImplementedError


class Backend:
    """后端接口。"""

    name: str = ""

    def list_tasks(self) -> List[str]:
        raise NotImplementedError

    def make_env(self, task: str, config: Optional[Dict] = None) -> Env:
        raise NotImplementedError


def register(name: str, factory) -> None:
    _REGISTRY[name] = factory


def get_backend(name: str) -> Backend:
    if name not in _REGISTRY:
        raise KeyError(f"unknown backend: {name}")
    return _REGISTRY[name]()


def registered() -> List[str]:
    return sorted(_REGISTRY)
