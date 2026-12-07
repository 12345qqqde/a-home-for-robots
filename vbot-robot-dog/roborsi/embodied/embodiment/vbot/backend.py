"""Vbot 后端与注册。

按 RoboRSI 契约：
    class VbotBackend(Backend):  list_tasks() / make_env(task)
    register("vbot-dog", lambda: VbotBackend())

再把 backend 名字映射到技能命名空间（agent_loop/config.py 的 _BACKEND_SKILL_NS）：
    "vbot-dog": "vbot"
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

try:
    from roborsi.embodied.agent_loop.env import Backend, Env, register
except ImportError:  # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))
    from roborsi.embodied.agent_loop.env import Backend, Env, register

from .env import VbotEnv

# 原子任务清单（对应 skills/atomic/<name>/SKILL.md）
TASKS: List[str] = [
    "look_around",       # 环视并报告环境
    "patrol_area",       # 区域内巡检，最后回原点
    "greet_person",      # 发现人后靠近并打招呼
    "return_home",       # 沿记忆原路返回
]


class VbotBackend(Backend):
    name = "vbot-dog"

    def list_tasks(self) -> List[str]:
        return list(TASKS)

    def make_env(self, task: str, config: Optional[Dict] = None) -> Env:
        return VbotEnv(task, config=config)


def make_mj_backend(start=(0.0, 0.0, 0.0), soc: float = 78.0,
                    charging: bool = False, motion_mode: str = "gait"):
    """MuJoCo 物理仿真后端（官方 URDF 模型 + 真物理）。"""
    from roborsi.embodied.embodiment.vbot.env import VbotEnv

    class MjBackend(VbotBackend):
        name = "vbot-mj"

        def make_env(self, task: str, config: Optional[Dict] = None):
            cfg = dict(config or {})

            def factory():
                from roborsi.embodied.embodiment.vbot.mj_sdk import MjVbotSDK

                return MjVbotSDK(start=start, soc=soc, charging=charging,
                                 motion_mode=motion_mode)

            cfg.setdefault("sdk_factory", factory)
            cfg.setdefault("memory_db", "/tmp/vbot_mj_memory.db")
            return VbotEnv(task, config=cfg)

    register("vbot-mj", lambda: MjBackend())
    return MjBackend()


def install() -> None:
    """注册到 RoboRSI registry（幂等）。"""
    register("vbot-dog", lambda: VbotBackend())


install()
