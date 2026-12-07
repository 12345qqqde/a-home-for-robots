"""Vbot 四足运动控制训练环境（Gymnasium）。

配方来自公开且已验证的成果，不是自己拍脑袋：
  * cagataydev/sac-unitree-go2-mujoco —— MacBook CPU 40min/8env/1.74M 步走出 21m
  * fport/getporti-lab go1_93M —— 官方 Go1 配方 Mac CPU 960env 2h05min 会走
  * N1CKX-MU/quadruped-rl-locomotion 的 21 个缺陷清单（尤其 B1 名义姿态超限位）

关键设定（照搬）：
  控制频率 50Hz（物理 0.002s × 10 步），动作 = 关节目标 = home + 0.5·a
  PD：Kp=35, Kd=0.5
  观测 48 维：机体系速度3 + 陀螺3 + 机体系重力3 + (关节角-home)12
              + 关节速度12 + 上一步动作12 + 指令(vx,vy,wz)3
  奖励：前进速度×5 + 存活×1 + 姿态×0.3 − 控制代价×0.001
        − 侧向漂移×0.3 − 平滑度×0.0001

本机适配（Vbot 特有）：
  * 小腿关节限位 [-2.6387, -0.7854] **不包含 0**，
    所以名义姿态必须用 IK 算出的 (thigh 0.7926, calf -1.5142)，不能用 qpos0
    —— 这正是 N1CKX-MU 记录的 B1 缺陷
  * 头部两个关节锁在 0，不参与策略
"""
from __future__ import annotations

import math
import os
from typing import Any, Dict, Optional, Tuple

import gymnasium as gym
import numpy as np
from gymnasium import spaces

os.environ.setdefault("MUJOCO_GL", "egl")
import mujoco  # noqa: E402

LEGS = ("FR", "FL", "RR", "RL")
JOINTS = [f"{L}_{p}_joint" for L in LEGS for p in ("hip", "thigh", "calf")]
HEAD = ["head_yaw_joint", "head_pitch_joint"]

# IK 名义姿态（足端在髋下 0.30m）
L1, L2 = 0.1985, 0.2140
STAND_FOOT_Z = -0.30


def leg_ik(fx: float, fz: float) -> Tuple[float, float]:
    X, Z = -fx, -fz
    d2 = X * X + Z * Z
    D = (d2 - L1 ** 2 - L2 ** 2) / (2 * L1 * L2)
    D = max(-1.0, min(1.0, D))
    th2 = -math.acos(D)
    th1 = math.atan2(X, Z) - math.atan2(L2 * math.sin(th2), L1 + L2 * math.cos(th2))
    return th1, th2


_TH, _CA = leg_ik(0.0, STAND_FOOT_Z)
HOME = {}
for _L in LEGS:
    HOME[f"{_L}_hip_joint"] = 0.0
    HOME[f"{_L}_thigh_joint"] = _TH
    HOME[f"{_L}_calf_joint"] = _CA

ACTION_SCALE = 0.5
# 配方给的 Kp35/Kd0.5 是 Go2 的；Vbot 电机力矩只有 17/34 N·m（Go2 更强），
# 实测 kp35 时姿态下垂到 z=0.237、倾斜 16.1°；kp100/kv4 时倾斜 0.1°、z=0.306。
KP, KD = 100.0, 4.0
CTRL_HZ = 50
DECIMATION = 10
EPISODE_STEPS = 1000
# 足端球半径 0.0225，IK 让足端在髋下 0.30m；
# 所以机身高度必须 ≥ 0.30 + 0.0225，否则初始就穿进地面被弹飞
# （实测设 0.32 时球底在 -0.021m，第一步足端就飞到 0.15m 高）
BASE_Z_NOMINAL = 0.335


class VbotLocoEnv(gym.Env):
    """平地速度跟踪。"""

    metadata = {"render_modes": []}

    def __init__(self, world_xml: str, command: Tuple[float, float, float] = (1.0, 0.0, 0.0),
                 randomize_cmd: bool = True, seed: Optional[int] = None) -> None:
        super().__init__()
        self.model = mujoco.MjModel.from_xml_path(world_xml)
        self.data = mujoco.MjData(self.model)
        self.dt = self.model.opt.timestep * DECIMATION

        # PD 增益按配方改写（模型里默认 kp=40/kv=2）
        # MuJoCo 位置执行器的正确布局（用 SDK 实测打印确认过）：
        #   force = gainprm[0]·ctrl + biasprm[0] + biasprm[1]·q + biasprm[2]·qd
        #   gainprm[0] = kp     biasprm[0] = 0
        #   biasprm[1] = -kp    biasprm[2] = -kv
        # 我先后把 -kp 错写成 biasprm[0]、又把 biasprm[1] 置 0，
        # 两次都等于把 PD 拆掉 → 关节跟踪误差 1.74rad、0.4s 必摔。
        for i in range(self.model.nu):
            nm = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, i)
            if nm and nm.startswith("act_"):
                self.model.actuator_gainprm[i, 0] = KP
                self.model.actuator_biasprm[i, 0] = 0.0
                self.model.actuator_biasprm[i, 1] = -KP
                self.model.actuator_biasprm[i, 2] = -KD

        j = self.model.joint("base_free")
        self._bq = int(self.model.jnt_qposadr[j.id])
        self._bv = int(self.model.jnt_dofadr[j.id])
        self._base = self.model.body("base").id
        self._aidx = {mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, i)[4:]: i
                      for i in range(self.model.nu)}
        self._jq = [int(self.model.jnt_qposadr[self.model.joint(n).id]) for n in JOINTS]
        self._jv = [int(self.model.jnt_dofadr[self.model.joint(n).id]) for n in JOINTS]
        self._hact = [self._aidx[n] for n in HEAD if n in self._aidx]
        self._lact = [self._aidx[n] for n in JOINTS]
        self._home = np.array([HOME[n] for n in JOINTS], dtype=np.float64)

        self.action_space = spaces.Box(-1.0, 1.0, (12,), dtype=np.float32)
        self.observation_space = spaces.Box(-np.inf, np.inf, (48,), dtype=np.float32)

        self._cmd = np.array(command, dtype=np.float64)
        self._randomize_cmd = randomize_cmd
        self._rng = np.random.default_rng(seed)
        self._last_action = np.zeros(12)
        self._steps = 0

    # ---------------- 工具 ----------------
    def _body_frame(self) -> np.ndarray:
        return self.data.xmat[self._base].reshape(3, 3)

    def _obs(self) -> np.ndarray:
        d = self.data
        R = self._body_frame()
        v_world = d.qvel[self._bv:self._bv + 3]
        w_world = d.qvel[self._bv + 3:self._bv + 6]
        v_body = R.T @ v_world
        w_body = R.T @ w_world
        g_body = R.T @ np.array([0.0, 0.0, -1.0])
        q = d.qpos[self._jq] - self._home
        qd = d.qvel[self._jv]
        return np.concatenate([v_body, w_body, g_body, q, qd,
                               self._last_action, self._cmd]).astype(np.float32)

    def _apply(self, action: np.ndarray) -> None:
        target = self._home + ACTION_SCALE * action
        for k, ai in enumerate(self._lact):
            self.data.ctrl[ai] = target[k]
        for ai in self._hact:
            self.data.ctrl[ai] = 0.0

    # ---------------- Gym API ----------------
    def reset(self, *, seed: Optional[int] = None, options: Optional[Dict] = None):
        if seed is not None:
            self._rng = np.random.default_rng(seed)
        m, d = self.model, self.data
        d.qpos[:] = m.qpos0
        for n, v in HOME.items():
            d.qpos[m.jnt_qposadr[m.joint(n).id]] = v
        # 初始位姿随机化（B8：单一初始条件会很脆）
        d.qpos[self._bq + 0] = self._rng.uniform(-0.05, 0.05)
        d.qpos[self._bq + 1] = self._rng.uniform(-0.05, 0.05)
        d.qpos[self._bq + 2] = BASE_Z_NOMINAL + self._rng.uniform(0.0, 0.02)
        yaw = self._rng.uniform(-0.1, 0.1)
        d.qpos[self._bq + 3:self._bq + 7] = [math.cos(yaw / 2), 0, 0, math.sin(yaw / 2)]
        d.qvel[:] = 0.0
        self._apply(np.zeros(12))
        mujoco.mj_forward(m, d)

        if self._randomize_cmd:
            self._cmd = np.array([
                self._rng.uniform(0.6, 1.4),
                self._rng.uniform(-0.3, 0.3),
                self._rng.uniform(-0.6, 0.6),
            ])
        self._last_action[:] = 0.0
        self._steps = 0
        return self._obs(), {}

    def step(self, action):
        m, d = self.model, self.data
        action = np.clip(np.asarray(action, dtype=np.float64), -1.0, 1.0)
        prev = self._last_action.copy()
        self._apply(action)
        for _ in range(DECIMATION):
            mujoco.mj_step(m, d)
        self._last_action = action
        self._steps += 1

        R = self._body_frame()
        v_body = R.T @ d.qvel[self._bv:self._bv + 3]
        w_body = R.T @ d.qvel[self._bv + 3:self._bv + 6]
        up = R[:, 2]

        # ---- 奖励：指令跟踪 ----
        # 之前照搬的 SAC 配方是 r_fwd = 5·v_body[0]（只奖励绝对前进速度），
        # 那个配方只要求"往前走"。我们要导航，必须跟踪 vx/vy/wz 指令，
        # 否则策略只会闷头前冲、不能转弯和横移，接进 navigate 也用不了。
        # 实测旧奖励下回合从 280 步掉到 78 步（越摔越快），且有"向前扑"套利空间。
        cmd = self._cmd
        ev = v_body[:2] - cmd[:2]
        ew = float(w_body[2] - cmd[2])
        r_cmd = (5.0 * math.exp(-2.0 * float(ev @ ev))
                 + 2.0 * math.exp(-2.0 * ew * ew))
        r_alive = 1.0
        r_up = 0.3 * float(up[2])
        r_ctrl = -0.001 * float(np.sum(np.square(action)))
        r_smooth = -0.0001 * float(np.sum(np.square(action - prev)))
        reward = r_cmd + r_alive + r_up + r_ctrl + r_smooth

        # ---- 终止 ----
        z = float(d.qpos[self._bq + 2])
        fallen = z < 0.18 or up[2] < 0.6
        terminated = bool(fallen)
        truncated = self._steps >= EPISODE_STEPS
        if terminated:
            # 加重到 -20：旧值 -5 时"摔倒前高速前冲"比"稳稳站住"更赚
            reward -= 20.0

        info = {"cmd_err": float(np.linalg.norm(ev)),
                "vx": float(v_body[0]), "vy": float(v_body[1]),
                "wz": float(w_body[2]), "z": z, "tilt": float(math.degrees(
                    math.acos(max(-1.0, min(1.0, up[2]))))),
                "x": float(d.qpos[self._bq + 0]),
                "y": float(d.qpos[self._bq + 1]),
                "yaw": float(math.atan2(R[1, 0], R[0, 0]))}
        return self._obs(), float(reward), terminated, truncated, info

    def close(self) -> None:
        pass
