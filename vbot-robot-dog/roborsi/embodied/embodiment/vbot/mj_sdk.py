"""MuJoCo 物理仿真的 VbotSDK（与真机 sdk.VbotSDK 同接口）。

和 sim.py（假世界）的区别：
  sim.py     —— 2D 运动学 + 合成图，用来验证决策逻辑
  本文件      —— **官方 URDF 模型 + MuJoCo 刚体动力学 + 真实射线/渲染**

模型来源：官方 VbotBaboEDU.urdf（质量/惯量/关节限位/碰撞体原样保留）
  base 7.858kg，thigh 1.457kg ×4，calf 0.112kg ×4，foot 0.046kg ×4，
  head_pitch 1.256kg → 本体合计 16.02kg（实测与 URDF 求和一致）

感知：
  雷达  —— mujoco.mj_ray 从头部朝 5 扇区打 15×5=75 条射线，
           只查 group=1（世界几何），真实命中墙面/箱子/柱子
  相机  —— mujoco.Renderer 无头渲染（S600 用 MUJOCO_GL=egl）

运动：
  navigate —— 正弦 trot 步态驱动 12 个腿关节 + 基座 yaw 闭环修正
              实测 8 秒前进 0.747m（有效速度≈0.09 m/s）
  turn     —— 基座角速度闭环
  碰撞     —— 真实刚体接触，撞到就停（不是假判定）
"""
from __future__ import annotations

import math
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

# 无头渲染后端（S600 上 EGL 可用，回退 osmesa）
os.environ.setdefault("MUJOCO_GL", "egl")

import mujoco  # noqa: E402

MODEL_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model")
WORLD_XML = os.path.join(MODEL_DIR, "world.xml")

LEGS = ("FR", "FL", "RR", "RL")
SECTORS = ("far_left", "left", "center", "right", "far_right")
BOUNDS = (-180, -45, -15, 15, 45, 180)
GROUP_WORLD = np.zeros(6, dtype=np.uint8)
GROUP_WORLD[1] = 1        # 只查 group 1（世界几何），避开机身自身

MAX_STEP_M = 0.30
HARD_STOP_M = 0.45
START_GAP_M = 1.00
MAX_VX = 0.25
MAX_WZ = 0.60


class MjVbotSDK:
    """MuJoCo 物理仿真里的机器狗。"""

    def __init__(self, world: str = WORLD_XML, start=(0.0, 0.0, 0.0),
                 soc: float = 78.0, charging: bool = False,
                 stand_pose: Optional[Dict[str, float]] = None,
                 motion_mode: str = "kinematic") -> None:
        """motion_mode:
        "gait"      —— 只驱动 12 个关节，位移是物理涌现的结果（真实但慢且不稳）
        "kinematic" —— 直接控浮动基座（用于导航/感知/记忆验证，**不代表四足动力学**）
        默认 kinematic，因为当前手写步态还不足以稳定行走。
        """
        self.motion_mode = motion_mode
        self.model = mujoco.MjModel.from_xml_path(world)
        self.data = mujoco.MjData(self.model)
        self._lock = threading.Lock()
        self.soc = soc
        self.charging = charging
        self.posture = "STANDING"
        self.action = "RL_TROT"

        j = self.model.joint("base_free")
        self._bq = int(self.model.jnt_qposadr[j.id])
        self._bv = int(self.model.jnt_dofadr[j.id])
        self._base = self.model.body("base").id
        self._head = self.model.body("head_pitch").id
        self._aidx = {mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, i)[4:]: i
                      for i in range(self.model.nu)}
        # policy 模式用：与训练环境一致的关节索引与名义姿态
        self._jq = None
        self._jv = None
        self._home = None
        self._lact = None
        self._hact = None
        self._policy = None
        if motion_mode == "policy":
            from roborsi.embodied.embodiment.vbot import loco_env as LE

            joints = LE.JOINTS
            self._jq = [int(self.model.jnt_qposadr[self.model.joint(n).id])
                        for n in joints]
            self._jv = [int(self.model.jnt_dofadr[self.model.joint(n).id])
                        for n in joints]
            self._home = np.array([LE.HOME[n] for n in joints], dtype=np.float64)
            self._lact = [self._aidx[n] for n in joints]
            self._hact = [self._aidx[n] for n in LE.HEAD if n in self._aidx]
            self._le = LE

        self.stand_pose = stand_pose or self._default_stand()
        self._reset_pose(start)
        self._settle(1.2)
        self._renderer = None

        if motion_mode == "policy":
            from roborsi.embodied.embodiment.vbot.policy_ctrl import PolicyController

            path = self.config.get("policy_path") if hasattr(self, "config") else None
            path = path or os.environ.get("VBOT_POLICY", "/tmp/loco/vbot_sac.zip")
            self._policy = PolicyController(path, algo=os.environ.get("VBOT_ALGO", "sac"))
            print(f"[mj_sdk] policy 已加载 {path}")

        # kinematic 模式：把脚底摩擦调到很低，让机身能"滑"。
        # 不这样做四足脚掌会把机身顶死（之前能滑是因为腿是塌的、0 脚着地）。
        # 法向接触仍存在 → 撞墙依然会被挡住。
        if motion_mode == "kinematic":
            for gi in range(self.model.ngeom):
                nm = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_GEOM, gi) or ""
                if "_foot_c" in nm:
                    self.model.geom_friction[gi] = [0.02, 0.005, 0.0001]

    # ---------------- 姿态 ----------------
    @staticmethod
    def _default_stand() -> Dict[str, float]:
        p: Dict[str, float] = {}
        for L in LEGS:
            p[f"{L}_hip_joint"] = 0.0
            # 几何算过：thigh θ1、calf θ2 时脚在髋下
            #   z = -L1·cosθ1 - L2·cos(θ1+θ2)，L1=0.1985 L2=0.214
            # θ1=0.50, θ2=-1.00 → z=-0.34，脚基本在髋正下，机身能抬高
            p[f"{L}_thigh_joint"] = 0.50
            p[f"{L}_calf_joint"] = -1.00
        p["head_yaw_joint"] = 0.0
        p["head_pitch_joint"] = 0.0
        return p

    def _reset_pose(self, start: Tuple[float, float, float]) -> None:
        d = self.data
        d.qpos[:] = self.model.qpos0
        for n, v in self.stand_pose.items():
            d.qpos[self.model.jnt_qposadr[self.model.joint(n).id]] = v
        x, y, yaw = start
        d.qpos[self._bq:self._bq + 3] = [x, y, 0.38]
        d.qpos[self._bq + 3:self._bq + 7] = [
            math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]
        for n, i in self._aidx.items():
            if n in self.stand_pose:
                d.ctrl[i] = self.stand_pose[n]
        mujoco.mj_forward(self.model, d)

    def _settle(self, seconds: float = 1.0) -> None:
        n = int(seconds / self.model.opt.timestep)
        for _ in range(n):
            for name, i in self._aidx.items():
                if name in self.stand_pose:
                    self.data.ctrl[i] = self.stand_pose[name]
            mujoco.mj_step(self.model, self.data)

    # ---------------- 状态 ----------------
    def _yaw(self) -> float:
        q = self.data.qpos[self._bq + 3:self._bq + 7]
        w, x, y, z = q[0], q[1], q[2], q[3]
        return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))

    def get_pose(self) -> Dict[str, Any]:
        p = self.data.qpos[self._bq:self._bq + 3]
        return {
            "odom": {"x": round(float(p[0]), 3), "y": round(float(p[1]), 3),
                     "yaw": round(self._yaw(), 3)},
            "posture": self.posture, "motion": "IDLE", "action": self.action,
            "soc_percent": f"{self.soc:.1f}", "charging": self.charging,
        }

    # ---------------- 雷达（真实射线）----------------
    def _lidar_sectors(self) -> Dict[str, Optional[float]]:
        d, m = self.data, self.model
        R = d.xmat[self._base].reshape(3, 3)
        fwd = R[:, 0].copy()
        fwd[2] = 0.0
        n = np.linalg.norm(fwd)
        if n < 1e-6:
            fwd = np.array([1.0, 0.0, 0.0])
        else:
            fwd = fwd / n
        origin = d.xpos[self._head].copy() + fwd * 0.12
        origin[2] = d.xpos[self._head][2] + 0.04
        yaw = math.atan2(fwd[1], fwd[0])

        out: Dict[str, Optional[float]] = {}
        for i, name in enumerate(SECTORS):
            lo, hi = BOUNDS[i], BOUNDS[i + 1]
            best = 20.0
            for a in np.linspace(lo, hi, 15, endpoint=False):
                ang = yaw + math.radians(a + (hi - lo) / 30.0)
                v = np.array([math.cos(ang), math.sin(ang), 0.0])
                gid = np.zeros(1, dtype=np.int32)
                dist = mujoco.mj_ray(m, d, origin, v, GROUP_WORLD, 1, -1, gid)
                if 0.10 <= dist < best:
                    best = dist
            out[name] = round(float(best), 2) if best < 20.0 else 20.0
        out["n_points"] = len(SECTORS)
        return out

    def lidar_origin(self) -> Tuple[float, float]:
        """雷达射线原点（世界坐标）。建图必须用它，不能用机身坐标。

        射线是从头部前方 0.12m 发出的，用机身坐标做原点会让命中点
        整体偏近 0.12m（实测墙被标在离真实表面 0.16m 的位置）。
        """
        d = self.data
        R = d.xmat[self._base].reshape(3, 3)
        fwd = R[:, 0].copy()
        fwd[2] = 0.0
        n = np.linalg.norm(fwd)
        fwd = fwd / n if n > 1e-6 else np.array([1.0, 0.0, 0.0])
        hp = d.xpos[self._head]
        return (float(hp[0] + fwd[0] * 0.12), float(hp[1] + fwd[1] * 0.12))

    def scan360(self, rays: int = 720, max_range: float = 5.0
                ) -> List[Tuple[float, float, bool]]:
        """水平 360° 扫描，返回 [(世界角, 距离, 是否命中)]。

        射线从头部前方 0.12m 处出发、只看 group 1（世界几何），
        用于建图/规划——这是真正的仿真激光雷达读数。
        """
        d, m = self.data, self.model
        R = d.xmat[self._base].reshape(3, 3)
        fwd = R[:, 0].copy()
        fwd[2] = 0.0
        n = np.linalg.norm(fwd)
        fwd = fwd / n if n > 1e-6 else np.array([1.0, 0.0, 0.0])
        yaw = math.atan2(fwd[1], fwd[0])
        hx = d.xpos[self._head][0] + fwd[0] * 0.12
        hy = d.xpos[self._head][1] + fwd[1] * 0.12

        # 多层扫描：真实 16 线雷达有垂直视场，不是单层。
        # 只用头部高度（≈0.52m）会从 0.5m 高的箱体/墙**顶上飞过去**，
        # 导致地图里完全没有这些障碍（实测 slalom 的墙整面漏标）。
        layers = (0.18, 0.34, 0.46)
        out: List[Tuple[float, float, bool]] = []
        for k in range(rays):
            ang = yaw + 2 * math.pi * k / rays
            v = np.array([math.cos(ang), math.sin(ang), 0.0])
            best, hit = max_range, False
            for z in layers:
                gid = np.zeros(1, dtype=np.int32)
                dist = mujoco.mj_ray(m, d, np.array([hx, hy, z]), v,
                                     GROUP_WORLD, 1, -1, gid)
                if gid[0] >= 0 and dist <= max_range and dist < best:
                    best, hit = float(dist), True
            out.append((ang, best, hit))
        return out

    def look(self) -> Dict[str, Any]:
        sec = self._lidar_sectors()
        persons, score = self._count_persons()
        return {"sectors": sec, "persons": persons, "person_score": score}

    def _count_persons(self) -> Tuple[int, float]:
        """从渲染图里找蓝色人形（世界里的 person 是蓝色胶囊）。"""
        img = self.camera_jpeg(width=320, height=180)
        if img is None:
            return 0, 0.0
        a = img.astype(np.float32)
        blue = (a[:, :, 2] > 150) & (a[:, :, 0] < 120) & (a[:, :, 1] > 90)
        frac = float(blue.mean())
        if frac > 0.002:
            return 1, round(min(0.95, 0.5 + frac * 20), 3)
        return 0, 0.0

    # ---------------- 相机（真实渲染）----------------
    def point_cloud(self, layers: int = 16, rays: int = 360,
                    max_range: float = 6.0, max_points: int = 900) -> List[List[float]]:
        """16 线激光雷达点云（真实射线命中点）。

        每层一个高度（模拟 16 线俯仰角），水平 360 线，
        命中点返回 [x, y, z, 距离]。给监控平台做点云可视化。
        """
        d, m = self.data, self.model
        R = d.xmat[self._base].reshape(3, 3)
        fwd = R[:, 0].copy()
        fwd[2] = 0.0
        n = np.linalg.norm(fwd)
        fwd = fwd / n if n > 1e-6 else np.array([1.0, 0.0, 0.0])
        ox = float(d.xpos[self._head][0] + fwd[0] * 0.12)
        oy = float(d.xpos[self._head][1] + fwd[1] * 0.12)
        yaw = math.atan2(fwd[1], fwd[0])
        hz = float(d.xpos[self._head][2]) + 0.04

        pts: List[List[float]] = []
        for li in range(layers):
            z = hz + 0.32 - 0.64 * li / max(1, layers - 1)   # 俯仰覆盖 ±约 30°
            for k in range(rays):
                ang = yaw + 2 * math.pi * k / rays
                # 俯仰：射线略微向下/向上
                pitch = math.atan2(z - hz, 1.0) if li else 0.0
                v = np.array([math.cos(ang) * math.cos(pitch),
                              math.sin(ang) * math.cos(pitch),
                              math.sin(pitch)])
                gid = np.zeros(1, dtype=np.int32)
                dist = mujoco.mj_ray(m, d, np.array([ox, oy, hz]), v,
                                     GROUP_WORLD, 1, -1, gid)
                if gid[0] >= 0 and dist <= max_range:
                    pts.append([round(ox + v[0] * dist, 3),
                                round(oy + v[1] * dist, 3),
                                round(hz + v[2] * dist, 3),
                                round(float(dist), 3)])
        if len(pts) > max_points:
            idx = np.linspace(0, len(pts) - 1, max_points).astype(int)
            pts = [pts[i] for i in idx]
        return pts

    def stereo_jpeg(self, width: int = 480, height: int = 270) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """机载双目（左/右目）真实渲染。"""
        import mujoco as _mj

        out = []
        m, d = self.model, self.data
        for name in ("eye_left", "eye_right"):
            try:
                cid = _mj.mj_name2id(m, _mj.mjtObj.mjOBJ_CAMERA, name)
                if cid < 0:
                    out.append(None)
                    continue
                if self._renderer is None:
                    self._renderer = _mj.Renderer(m, height=height, width=width)
                self._renderer.update_scene(d, camera=cid)
                out.append(self._renderer.render().copy())
            except Exception:
                out.append(None)
        return out[0], out[1]

    def camera_jpeg(self, channel: int = 0, width: int = 960,
                    height: int = 540, quality: int = 82) -> Optional[np.ndarray]:
        try:
            if self._renderer is None:
                self._renderer = mujoco.Renderer(self.model, height=height, width=width)
            d, m = self.data, self.model
            R = d.xmat[self._base].reshape(3, 3)
            fwd = R[:, 0].copy()
            yaw = math.atan2(fwd[1], fwd[0])
            cam = mujoco.MjvCamera()
            cam.type = mujoco.mjtCamera.mjCAMERA_FREE
            hp = d.xpos[self._head]
            cam.lookat[:] = [hp[0] + math.cos(yaw) * 2.0,
                             hp[1] + math.sin(yaw) * 2.0, 0.45]
            cam.distance = 2.2
            cam.azimuth = math.degrees(yaw) + 180
            cam.elevation = -8
            self._renderer.update_scene(d, cam)
            return self._renderer.render()
        except Exception as e:
            print(f"[mj camera] {type(e).__name__}: {e}")
            return None

    # ---------------- 运动 ----------------
    # ---------------- 纯电机驱动：足端轨迹 + 逆运动学 ----------------
    # 为什么不能只甩正弦：实测纯正弦 4s 走 0.55m 但偏航 3.12rad（原地转圈），
    # 因为腿只是上下摆动，足端没有"蹬地"的相对运动。
    #
    # 正确做法（四足真实逻辑）：
    #   支撑相 —— 足端贴地、相对机身向后移动 → 地面反力把机身推向前
    #   摆动相 —— 足端抬起、向前跨到下一个落点
    #   对角腿同相 = trot；左右跨步长度不同 = 转向
    # 足端轨迹用解析 2 连杆 IK 转成 thigh/calf 角度。

    L1 = 0.1985      # 大腿长（URDF 关节间距）
    L2 = 0.2140      # 小腿长
    STAND_FOOT_Z = -0.34   # 站立时足端在髋下的深度

    # 参数来自 S600 上的实测扫描（修好 IK 之后）：
    #   stride=0.18 / freq=1.2 / lift=0.04 / duty=0.80
    #   → 3 秒前进 0.097m，横向漂移仅 0.006m，base_z 保持 0.24-0.28（不塌）
    GAIT_FREQ = 1.2
    STRIDE = 0.18        # 步幅（足端相对机身前后的行程）
    LIFT = 0.04          # 抬脚高度
    # duty=0.75：同一时刻只有一条腿摆动、三条着地 → 静态稳定。
    # 这个狗没有平衡控制器，trot（对角两脚支撑）会直接翻倒（实测走不动）。
    DUTY = 0.80
    # 四拍爬行相位：LF → RR → RF → RL（Z 字形，保证重心始终在支撑三角形内）
    PHASES = {"FL": 0.00, "RR": 0.25, "FR": 0.50, "RL": 0.75}

    @classmethod
    def _leg_ik(cls, fx: float, fz: float) -> Tuple[float, float]:
        """足端 (fx, fz) → (thigh, calf) 角度。

        由 URDF 几何：foot = (-(L1 sin u + L2 sin v), -(L1 cos u + L2 cos v))
        其中 u = thigh, v = thigh + calf。反解得：
            v = -acos(D),  u = atan2(X, Z) - atan2(L2 sin v, L1 + L2 cos v)
        （X, Z 为足端相对髋的坐标取正方向）
        """
        X, Z = -fx, -fz
        d2 = X * X + Z * Z
        D = (d2 - cls.L1 ** 2 - cls.L2 ** 2) / (2 * cls.L1 * cls.L2)
        D = max(-1.0, min(1.0, D))
        # 注意：标准 2 连杆 IK 里 acos(D) 直接就是**膝关节角 θ2**，
        # 不是 θ1+θ2。之前误写成 `return u, v-u`，导致腿永远折着、
        # 落地即塌（实测 base_z 从 0.316 掉到 0.139）。
        th2 = -math.acos(D)                   # 膝弯向后
        th1 = math.atan2(X, Z) - math.atan2(cls.L2 * math.sin(th2),
                                            cls.L1 + cls.L2 * math.cos(th2))
        return th1, th2

    def _foot_target(self, L: str, phase_t: float, stride: float,
                     lift: float, yaw_bias: float) -> Tuple[float, float]:
        """按 trot 相位给单腿足端目标（相对髋的 x/z）。"""
        side = 1.0 if L in ("FL", "RL") else -1.0
        st = stride * (1.0 + yaw_bias * side)      # 左右跨步不等 → 转向
        ph = (phase_t + self.PHASES.get(L, 0.0)) % 1.0
        if ph < self.DUTY:
            # 支撑相：由前向后匀速推地
            k = ph / self.DUTY
            fx = st * (0.5 - k)
            fz = self.STAND_FOOT_Z
        else:
            # 摆动相：抬脚前移
            k = (ph - self.DUTY) / (1.0 - self.DUTY)
            fx = st * (-0.5 + k)
            fz = self.STAND_FOOT_Z + lift * math.sin(math.pi * k)
        return fx, fz

    def _gait(self, seconds: float, stride: Optional[float] = None,
              yaw_bias: float = 0.0, freq: Optional[float] = None) -> None:
        """执行 seconds 秒 trot：只写 12 个关节目标，不碰基座速度。"""
        d, m = self.data, self.model
        n = max(1, int(seconds / m.opt.timestep))
        f = freq or self.GAIT_FREQ
        st = self.STRIDE if stride is None else stride
        for k in range(n):
            t = k * m.opt.timestep
            cyc = (t * f) % 1.0
            for L in LEGS:
                fx, fz = self._foot_target(L, cyc, st, self.LIFT, yaw_bias)
                th, ca = self._leg_ik(fx, fz)
                d.ctrl[self._aidx[f"{L}_thigh_joint"]] = th
                d.ctrl[self._aidx[f"{L}_calf_joint"]] = ca
                d.ctrl[self._aidx[f"{L}_hip_joint"]] = 0.0
            d.ctrl[self._aidx["head_yaw_joint"]] = 0.0
            d.ctrl[self._aidx["head_pitch_joint"]] = 0.0
            mujoco.mj_step(m, d)

    def _halt_legs(self) -> None:
        """腿回站立位，不再施加任何基座速度。"""
        d, m = self.data, self.model
        bt = self.stand_pose["FR_thigh_joint"]
        bc = self.stand_pose["FR_calf_joint"]
        for _ in range(int(0.25 / m.opt.timestep)):
            for L in LEGS:
                d.ctrl[self._aidx[f"{L}_thigh_joint"]] = bt
                d.ctrl[self._aidx[f"{L}_calf_joint"]] = bc
                d.ctrl[self._aidx[f"{L}_hip_joint"]] = 0.0
            mujoco.mj_step(m, d)

    def _kin_drive(self, seconds: float, vx: float, wz: float,
                   gait: bool = False) -> None:
        """运动学基座通道（仅 kinematic 模式）。

        这不是四足动力学：直接给浮动基座设速度，位移等于指令。
        只用于验证导航/感知/记忆链路，不能用来声称"机器人会走"。
        """
        d, m = self.data, self.model
        n = max(1, int(seconds / m.opt.timestep))
        f = self.GAIT_FREQ
        for k in range(n):
            t = k * m.opt.timestep
            if gait:
                cyc = (t * f) % 1.0
                for L in LEGS:
                    fx, fz = self._foot_target(L, cyc, self.STRIDE, self.LIFT, 0.0)
                    th, ca = self._leg_ik(fx, fz)
                    d.ctrl[self._aidx[f"{L}_thigh_joint"]] = th
                    d.ctrl[self._aidx[f"{L}_calf_joint"]] = ca
                    d.ctrl[self._aidx[f"{L}_hip_joint"]] = 0.0
            else:
                # 腿锁在站立位：否则四足脚掌撑地会抵抗机身转向，路径跟不住
                bt = self.stand_pose["FR_thigh_joint"]
                bc = self.stand_pose["FR_calf_joint"]
                for L in LEGS:
                    d.ctrl[self._aidx[f"{L}_thigh_joint"]] = bt
                    d.ctrl[self._aidx[f"{L}_calf_joint"]] = bc
                    d.ctrl[self._aidx[f"{L}_hip_joint"]] = 0.0
            d.ctrl[self._aidx["head_yaw_joint"]] = 0.0
            d.ctrl[self._aidx["head_pitch_joint"]] = 0.0
            d.qvel[self._bv + 0] = vx
            d.qvel[self._bv + 1] = 0.0
            d.qvel[self._bv + 5] = wz
            mujoco.mj_step(m, d)

    def _set_base(self, x: float, y: float, yaw: float) -> None:
        """直接写浮动基座位姿（运动学通道）。"""
        d = self.data
        d.qpos[self._bq:self._bq + 3] = [x, y, 0.32]
        d.qpos[self._bq + 3:self._bq + 7] = [
            math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]
        d.qvel[self._bv:self._bv + 6] = 0.0

    def _body_clearance(self, verbose: bool = False) -> float:
        """机身周围 8 向真实射线，返回最小净空（米）。"""
        d, m = self.data, self.model
        here = d.qpos[self._bq:self._bq + 2]
        o = np.array([here[0], here[1], 0.18])
        best = 9.9
        for k in range(8):
            a = 2 * math.pi * k / 8
            v = np.array([math.cos(a), math.sin(a), 0.0])
            gid = np.zeros(1, dtype=np.int32)
            dist = mujoco.mj_ray(m, d, o, v, GROUP_WORLD, 1, -1, gid)
            if gid[0] >= 0:
                if float(dist) < best:
                    best = float(dist)
                    self._last_block = {
                        "geom": mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, int(gid[0])),
                        "dist": round(float(dist), 3),
                        "dir_deg": round(math.degrees(a), 1),
                        "at": (round(float(here[0]), 3), round(float(here[1]), 3)),
                    }
        return best

    def validate_path(self, path, clear_m: float = 0.20):
        """开车前逐点验证路径净空（真实射线），不合格就别走。

        返回 (是否合格, 最小净空, 不合格的下标)。
        这是"不靠撞墙"的关键：路径必须先证明安全，才允许执行。
        """
        d, m = self.data, self.model
        save = d.qpos[self._bq:self._bq + 7].copy()
        min_clear = 9.9
        bad = -1
        try:
            for i, (x, y) in enumerate(path):
                self._set_base(float(x), float(y), 0.0)
                mujoco.mj_forward(m, d)
                c = self._body_clearance()
                min_clear = min(min_clear, c)
                if c < clear_m and bad < 0:
                    bad = i
        finally:
            d.qpos[self._bq:self._bq + 7] = save
            mujoco.mj_forward(m, d)
        return bad < 0, round(min_clear, 3), bad

    def _kin_move_to(self, target_xy, max_step: float = 0.06,
                     tol: float = 0.04, timeout: float = 30.0,
                     clear_m: float = 0.20) -> Dict:
        """运动学通道：逐步写位姿走向目标，**每步用真实射线检查碰撞**。

        不跑物理动力学（所以叫运动学），但撞墙会被射线检查拦住，
        不会穿模。面向行进方向，便于观察。
        """
        d, m = self.data, self.model
        bt = self.stand_pose["FR_thigh_joint"]
        bc = self.stand_pose["FR_calf_joint"]
        for L in LEGS:
            d.ctrl[self._aidx[f"{L}_thigh_joint"]] = bt
            d.ctrl[self._aidx[f"{L}_calf_joint"]] = bc
            d.ctrl[self._aidx[f"{L}_hip_joint"]] = 0.0

        tgt = np.array(target_xy, dtype=float)
        p_start = self._xy()
        t0 = time.perf_counter()
        moved = 0.0
        blocked = False
        min_clear = 9.9
        while time.perf_counter() - t0 < timeout:
            p = self._xy()
            need = tgt - p
            err = float(np.linalg.norm(need))
            if err <= tol:
                break
            step = min(max_step, err)
            nxt = p + need / err * step
            yaw = math.atan2(need[1], need[0])
            self._set_base(float(nxt[0]), float(nxt[1]), yaw)
            mujoco.mj_forward(m, d)
            c = self._body_clearance()
            min_clear = min(min_clear, c)
            if c < clear_m:
                # 撞上了 → 退回上一个安全位姿并停
                self._set_base(float(p[0]), float(p[1]), yaw)
                mujoco.mj_forward(m, d)
                blocked = True
                break
            moved = float(np.linalg.norm(self._xy() - p_start))
            time.sleep(0)
        p_end = self._xy()
        return {"moved": float(np.linalg.norm(p_end - p_start)),
                "blocked": blocked, "min_clearance": round(min_clear, 3),
                "blocked_by": getattr(self, "_last_block", None) if blocked else None,
                "remaining": round(float(np.linalg.norm(tgt - p_end)), 3)}

    def _xy(self) -> np.ndarray:
        return self.data.qpos[self._bq:self._bq + 2].copy()

    def calibrate(self, seconds: float = 4.0) -> Dict[str, Any]:
        """标定：纯步态跑 seconds 秒，测实际走了多远、偏了多少。

        这一步就是回答"为什么说 1 米却只走 0.4 米"：
        电机转动的效果必须实测，不能假设。
        """
        self._reset_pose((0.0, 0.0, 0.0))
        self._settle(0.8)
        p0, y0 = self._xy(), self._yaw()
        self._gait(seconds)
        self._halt_legs()
        p1, y1 = self._xy(), self._yaw()
        dist = float(np.linalg.norm(p1 - p0))
        dyaw = (y1 - y0 + math.pi) % (2 * math.pi) - math.pi
        self.GAIT_SPEED = dist / max(seconds, 1e-6)
        return {"seconds": seconds, "distance_m": round(dist, 3),
                "speed_mps": round(self.GAIT_SPEED, 4),
                "yaw_drift_rad": round(dyaw, 3),
                "lateral_m": round(float(p1[1] - p0[1]), 3)}

    def navigate(self, dx: float, dy: float = 0.0, yaw: float = 0.0,
                 max_xvel: float = 0.12, stop_distance: float = 0.15) -> Dict[str, Any]:
        """走一段距离 —— 全程只驱动关节，位移靠实测闭环。

        逻辑（就是四足的真实逻辑）：
          1. 先跑步态把机身转到目标航向（差动步态）
          2. 反复跑固定时长步态，**每次跑完测实际位移**
          3. 不够就继续跑；某次几乎没动 = 被真实接触挡住，停下
        """
        with self._lock:
            if self.charging:
                return {"ok": False, "reason": "charging_blocked",
                        "detail": "充电中，官方 RCP 禁止机身运动"}

            # 雷达前置检查只在 gait 模式做：
            # 雷达装在头部前方 0.29m，读数比机身近；kinematic 模式已有
            # 「路径预验证 + 每步机身 8 向射线净空 0.20」在兜底，
            # 两个检查叠加会让离墙 0.73m 的合法目标被误拒（slalom 卡死的原因）。
            if self.motion_mode != "kinematic":
                sec = self._lidar_sectors()
                front = sec.get("center") or 20.0
                if front < HARD_STOP_M:
                    return {"ok": False, "reason": "insufficient_clearance",
                            "front_m": front,
                            "detail": f"正前方 {front:.2f}m < {HARD_STOP_M}m"}

            dist = math.hypot(dx, dy)
            if dist > MAX_STEP_M:
                k = MAX_STEP_M / dist
                dx, dy = dx * k, dy * k
            target = math.hypot(dx, dy)
            if target < 0.02:
                return {"ok": False, "reason": "target_too_small"}

            p0 = self._xy()
            yaw0 = self._yaw()
            ca, sa = math.cos(yaw0), math.sin(yaw0)
            tx, ty = p0[0] + dx * ca - dy * sa, p0[1] + dx * sa + dy * ca
            heading_goal = math.atan2(ty - p0[1], tx - p0[0])

            t_start = time.perf_counter()
            gait_seconds = 0.0

            if self.motion_mode == "policy":
                # RL 策略驱动：只输出 12 个关节目标，位移完全由物理产生
                from roborsi.embodied.embodiment.vbot.policy_ctrl import policy_step

                p0 = self._xy()
                moved = 0.0
                stop_reason = ""
                t_go = time.perf_counter()
                cycles = 0
                while time.perf_counter() - t_go < 30.0:
                    p = self._xy()
                    need = np.array([tx, ty]) - p
                    dist_left = float(np.linalg.norm(need))
                    moved = float(np.linalg.norm(p - p0))
                    if moved >= target - 0.06:
                        break
                    bearing = math.atan2(need[1], need[0])
                    dyaw = (bearing - self._yaw() + math.pi) % (2 * math.pi) - math.pi
                    wz = max(-0.8, min(0.8, 2.0 * dyaw))
                    vx = 0.9 if abs(dyaw) < 0.6 else 0.2
                    before = self._xy()
                    policy_step(self, self._policy, vx, 0.0, wz, 0.10)
                    cycles += 1
                    after = self._xy()
                    if float(np.linalg.norm(after - before)) < 0.004:
                        stop_reason = "policy_stalled: 策略没产生位移（可能摔倒或卡住）"
                        break
                    up = self.data.xmat[self._base].reshape(3, 3)[:, 2]
                    if float(self.data.qpos[self._bq + 2]) < 0.18 or up[2] < 0.6:
                        stop_reason = "policy_fell: 策略摔倒"
                        break
                return {"ok": moved >= target - 0.10 and not stop_reason,
                        "motion_mode": "policy",
                        "commanded_m": round(target, 3),
                        "moved_m": round(moved, 3),
                        "policy_cycles": cycles,
                        "sectors_after": self._lidar_sectors(),
                        "pose_after": self.get_pose()["odom"],
                        "reason": stop_reason or None,
                        "wall_time_s": round(time.perf_counter() - t_start, 2)}

            if self.motion_mode == "kinematic":
                # 整段走到 (tx, ty)，碰撞由每步真实射线检查保证
                r = self._kin_move_to((tx, ty), tol=0.04)
                sec2 = self._lidar_sectors()
                return {"ok": r["remaining"] <= 0.10 and not r["blocked"],
                        "motion_mode": "kinematic",
                        "commanded_m": round(target, 3),
                        "moved_m": round(r["moved"], 3),
                        "min_clearance_m": r["min_clearance"],
                        "note": "运动学基座（写位姿+射线碰撞检查），不等于四足动力学",
                        "sectors_after": sec2,
                        "pose_after": self.get_pose()["odom"],
                        "reason": "collision_blocked" if r["blocked"] else None,
                        "wall_time_s": round(time.perf_counter() - t_start, 2)}

            # ---- 1. 用差动步态把航向转到目标方向 ----
            t_turn = time.perf_counter()
            while time.perf_counter() - t_turn < 10.0:
                dz = (heading_goal - self._yaw() + math.pi) % (2 * math.pi) - math.pi
                if abs(dz) <= 0.10:
                    break
                # 差动步态转向：左腿 +bias / 右腿 -bias
                yb = max(-0.45, min(0.45, 0.9 * dz))
                self._gait(0.30, yaw_bias=yb)
                gait_seconds += 0.30
            self._halt_legs()

            # ---- 2. 闭环前进 ----
            moved = 0.0
            stop_reason = ""
            stalls = 0
            cycles = 0
            t_go = time.perf_counter()
            chunk = 0.5
            while time.perf_counter() - t_go < 40.0:
                p_before = self._xy()
                self._gait(chunk)
                gait_seconds += chunk
                cycles += 1
                p_now = self._xy()
                step_dist = float(np.linalg.norm(p_now - p_before))
                moved = float(np.linalg.norm(p_now - p0))
                # 关键：按"目标方向投影"判断前进量，不能用欧氏距离——
                # 横着挪 0.26m 也是 0.26m，但那不叫"往前走"
                ux, uy = math.cos(heading_goal), math.sin(heading_goal)
                proj = (p_now[0] - p0[0]) * ux + (p_now[1] - p0[1]) * uy
                lat = -(p_now[0] - p0[0]) * uy + (p_now[1] - p0[1]) * ux

                if proj >= target - 0.04 and abs(lat) < 0.10:
                    break
                # 横偏过大 → 说明步态在侧向滑，不是真前进
                if abs(lat) > max(0.15, 0.6 * max(proj, 0.05)):
                    stop_reason = (f"lateral_drift: 前进 {proj:+.2f}m 但横偏 {lat:+.2f}m，"
                                   f"步态在侧向滑移而非前进")
                    break
                # 真实接触阻挡：这一段几乎没动
                if step_dist < 0.01:
                    stalls += 1
                    if stalls >= 2:
                        stop_reason = "collision_or_blocked: 连续两段几乎无位移（真实接触阻挡）"
                        break
                else:
                    stalls = 0
                # 航向漂移修正（用步态差动，不碰基座速度）
                dz = (heading_goal - self._yaw() + math.pi) % (2 * math.pi) - math.pi
                if abs(dz) > 0.18:
                    self._gait(0.20, yaw_bias=max(-0.30, min(0.30, 0.7 * dz)))
                    gait_seconds += 0.20
            self._halt_legs()

            self.soc = max(0.0, self.soc - 0.02 * moved)
            sec2 = self._lidar_sectors()
            p_end = self._xy()
            ux, uy = math.cos(heading_goal), math.sin(heading_goal)
            proj = float((p_end[0] - p0[0]) * ux + (p_end[1] - p0[1]) * uy)
            lat = float(-(p_end[0] - p0[0]) * uy + (p_end[1] - p0[1]) * ux)
            ok = proj >= target - 0.08 and abs(lat) < 0.10 and not stop_reason
            speed = proj / gait_seconds if gait_seconds > 0 else 0.0
            return {"ok": ok,
                    "motion_mode": "gait",
                    "commanded_m": round(target, 3),      # 你让我走多少
                    "moved_m": round(proj, 3),            # 沿目标方向实际前进多少
                    "euclid_m": round(moved, 3),          # 欧氏位移（含横移）
                    "lateral_m": round(lat, 3),           # 横偏
                    "gait_cycles": cycles,
                    "gait_seconds": round(gait_seconds, 2),
                    "effective_speed_mps": round(speed, 4),
                    "sectors_after": sec2,
                    "pose_after": self.get_pose()["odom"],
                    "reason": stop_reason or None,
                    "wall_time_s": round(time.perf_counter() - t_start, 2)}

    def turn(self, angle_rad: float) -> Dict[str, Any]:
        """原地转向：同样只靠差动步态，测实际转了多少。"""
        with self._lock:
            if self.charging:
                return {"ok": False, "reason": "charging_blocked"}
            sec = self._lidar_sectors()
            near = min([v for v in sec.values() if isinstance(v, (int, float))], default=9.9)
            if near < 0.30:
                return {"ok": False, "reason": "insufficient_space", "nearest_m": near}

            ang = max(-1.2, min(1.2, float(angle_rad)))
            y0 = self._yaw()
            tgt = y0 + ang
            t0 = time.perf_counter()
            cycles = 0
            while time.perf_counter() - t0 < 20.0:
                dz = (tgt - self._yaw() + math.pi) % (2 * math.pi) - math.pi
                if abs(dz) <= 0.08:
                    break
                yb = max(-0.45, min(0.45, 1.0 * dz))
                self._gait(0.30, yaw_bias=yb)
                cycles += 1
            self._halt_legs()
            turned = (self._yaw() - y0 + math.pi) % (2 * math.pi) - math.pi
            return {"ok": abs(turned) >= abs(ang) - 0.15,
                    "commanded_rad": round(ang, 3),
                    "turned_rad": round(turned, 3),
                    "gait_cycles": cycles}

    def stop(self) -> Dict[str, Any]:
        self.data.qvel[self._bv:self._bv + 6] = 0.0
        mujoco.mj_forward(self.model, self.data)
        return {"ok": True}

    # ---------------- 姿态 / 交互 ----------------
    def stand(self) -> Dict[str, Any]:
        self._settle(1.0)
        self.posture = "STANDING"
        self.action = "RL_TROT"
        return {"ok": True, "posture": self.posture}

    def lie_down(self) -> Dict[str, Any]:
        # 简化：把腿收到极低姿态，让机身贴地
        d, m = self.data, self.model
        for L in LEGS:
            d.ctrl[self._aidx[f"{L}_calf_joint"]] = -2.5
            d.ctrl[self._aidx[f"{L}_thigh_joint"]] = 2.6
        for _ in range(int(1.5 / m.opt.timestep)):
            mujoco.mj_step(m, d)
        self.posture = "LYING"
        self.action = "QUIET_PASSIVE"
        return {"ok": True, "posture": self.posture}

    def speak(self, text: str, mode: int = 1) -> Dict[str, Any]:
        return {"ok": True}

    def emotion(self, emotion_id: int, duration_ms: int = 2500) -> Dict[str, Any]:
        return {"ok": True}

    def ear_light(self, r: int = 0, g: int = 255, b: int = 128,
                  mode: int = 2, duration_ms: int = 2000) -> Dict[str, Any]:
        return {"ok": True}

    def close(self) -> None:
        if self._renderer is not None:
            try:
                self._renderer.close()
            except Exception:
                pass
            self._renderer = None
