"""把训练好的运动策略接进 SDK：motion_mode="policy"。

与 kinematic / gait 的区别：
  kinematic  写位姿 + 射线检查（导航验证用，不等于四足动力学）
  gait       手写足端轨迹步态（不稳）
  policy     **RL 训练出来的策略**，只输出 12 个关节目标，位移完全由物理产生

策略与环境必须严格一致（观测布局、动作缩放、PD 增益、名义姿态），
所以这里直接复用 loco_env 的常量，避免两处定义漂移。
"""
from __future__ import annotations

import math
import os
from typing import Optional, Tuple

import numpy as np

from . import loco_env as LE


class PolicyController:
    """加载 SB3 策略，按 50Hz 输出关节目标。"""

    def __init__(self, model_path: str, algo: str = "sac") -> None:
        from stable_baselines3 import PPO, SAC

        cls = SAC if algo.lower() == "sac" else PPO
        self.model = cls.load(model_path, device="cpu")
        self.cmd = np.zeros(3, dtype=np.float64)
        self.last_action = np.zeros(12, dtype=np.float64)

    @staticmethod
    def obs(sdk, cmd: np.ndarray, last_action: np.ndarray) -> np.ndarray:
        """与 loco_env.VbotLocoEnv._obs 完全一致的 48 维观测。"""
        d = sdk.data
        R = d.xmat[sdk._base].reshape(3, 3)
        v_body = R.T @ d.qvel[sdk._bv:sdk._bv + 3]
        w_body = R.T @ d.qvel[sdk._bv + 3:sdk._bv + 6]
        g_body = R.T @ np.array([0.0, 0.0, -1.0])
        q = d.qpos[sdk._jq] - sdk._home
        qd = d.qvel[sdk._jv]
        return np.concatenate([v_body, w_body, g_body, q, qd,
                               last_action, cmd]).astype(np.float32)

    def act(self, sdk, cmd: np.ndarray) -> np.ndarray:
        o = self.obs(sdk, cmd, self.last_action)
        a, _ = self.model.predict(o, deterministic=True)
        a = np.clip(np.asarray(a, dtype=np.float64), -1.0, 1.0)
        self.last_action = a
        return a


def policy_step(sdk, ctrl: PolicyController, vx: float, vy: float, wz: float,
                seconds: float) -> dict:
    """按策略跑 seconds 秒（50Hz），返回机身状态。"""
    import mujoco

    d, m = sdk.data, sdk.model
    cmd = np.array([vx, vy, wz], dtype=np.float64)
    n = max(1, int(seconds / (m.opt.timestep * LE.DECIMATION)))
    for _ in range(n):
        a = ctrl.act(sdk, cmd)
        target = sdk._home + LE.ACTION_SCALE * a
        for k, ai in enumerate(sdk._lact):
            d.ctrl[ai] = target[k]
        for ai in sdk._hact:
            d.ctrl[ai] = 0.0
        for _ in range(LE.DECIMATION):
            mujoco.mj_step(m, d)
    return sdk.get_pose()["odom"]
