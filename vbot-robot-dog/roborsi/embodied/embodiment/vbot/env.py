"""Vbot 机器狗 Env：RoboRSI 真机接入层。

安全策略（RoboRSI 要求放在 Env/skill，不放 prompt）：
  * 所有运动经 SDK 的限位与雷达门
  * reset() 保证回到安全状态（停速 + 站立确认）
  * close() 一定被调用，内部停速并释放发布器
  * check_success() 返回 None（真机无判据，由 Reviewer 看画面裁定）
"""
from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict, List, Optional

import numpy as np

# 兼容两种部署：作为 roborsi 包，或独立目录
try:
    from roborsi.embodied.agent_loop.env import Env, Observation
except ImportError:  # pragma: no cover
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from agent_loop.env import Env, Observation

from .memory import SpatialMemory
from .sdk import VbotSDK


class VbotEnv(Env):
    """真机环境。一个 episode = 一个任务。"""

    backend_name = "vbot-dog"

    def __init__(self, task: str, config: Optional[Dict] = None) -> None:
        self.task = task
        self.config = config or {}
        self.instruction = ""
        # 允许注入仿真 SDK（sdk_factory），这样 skills 与安全逻辑完全复用
        factory = self.config.get("sdk_factory")
        self.sdk = factory() if factory else VbotSDK()
        self._cameras = self.config.get("cameras", ["head"])
        self.log: List[Dict[str, Any]] = []
        # 长期雷达空间记忆（SQLite 持久化，跨重启可读）
        self.memory = SpatialMemory(
            path=self.config.get("memory_db", "/tmp/vbot_memory.db"),
            session=self.config.get("session"),
        )
        self._record_origin()

    # ---------------- 生命周期 ----------------
    def reset(self, seed: int) -> Observation:
        # 真机不能重置场景：停稳 + 确保站立，然后读取本 episode 的指令
        self.sdk.stop()
        st = self.sdk.get_pose()
        if st.get("posture") == "LYING":
            self.sdk.stand()
        self.instruction = self.config.get("instruction") or self.task
        self.log.append({"t": time.time(), "kind": "reset",
                         "posture": st.get("posture")})
        return self.take_snapshot()

    def take_snapshot(self) -> Observation:
        pose = self.sdk.get_pose()
        look = self.sdk.look()
        images: Dict[str, np.ndarray] = {}
        if "head" in self._cameras:
            img = self.sdk.camera_jpeg(width=1280, height=720)
            if img is not None:
                images["head"] = img
        return Observation(
            images=images,
            state={
                "odom": pose.get("odom", {}),
                "posture": pose.get("posture"),
                "motion": pose.get("motion"),
                "action": pose.get("action"),
                "soc_percent": pose.get("soc_percent"),
                "charging": pose.get("charging"),
                "sectors": look.get("sectors") if isinstance(look.get("sectors"), dict) else {},
                "persons": look.get("persons", 0),
                "person_score": look.get("person_score", 0.0),
            },
            extras={
                "instruction": self.instruction,
                "memory": {
                    "waypoints": self.memory.summary().get("this_session_waypoints"),
                    "traveled_m": self.memory.summary().get("traveled_m"),
                    "env_changes": self.memory.summary().get("env_changes"),
                },
            },
        )

    def check_success(self):
        return None

    def close(self) -> None:
        try:
            self.sdk.stop()
        finally:
            self.sdk.close()
            try:
                self.memory.close()
            except Exception:
                pass

    # ---------------- 长期记忆 ----------------
    def _record_origin(self) -> None:
        try:
            self.record("origin")
        except Exception:
            pass

    def record(self, action: str, note: str = "") -> None:
        """把当前位置 + 雷达快照写进长期记忆。"""
        try:
            pose = self.sdk.get_pose()
            sectors = (self.sdk.look().get("sectors") or {})
            self.memory.record(pose.get("odom"), sectors, action, note)
        except Exception as e:
            self.log_event("memory_error", error=str(e))

    def recall(self, n: int = 12) -> Dict[str, Any]:
        return {
            "summary": self.memory.summary(),
            "recent": [w.to_dict() for w in self.memory.history(n)],
        }

    # ---------------- 给 skill 用的记录 ----------------
    def log_event(self, kind: str, **kw) -> None:
        self.log.append({"t": time.time(), "kind": kind, **kw})
