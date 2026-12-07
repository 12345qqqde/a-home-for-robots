"""避障：把深度图或激光扫描转成「前方能不能走、要不要转向」。

支持三种输入：
  * 深度图（Orbbec Gemini 335 等）—— 最直接，分区域统计最近距离
  * 激光雷达扫描（LaserScan 数组）—— 极坐标，按角度分扇区
  * 模拟 —— 调试用

输出是「扇区距离表」，再由 `AvoidancePolicy` 决定动作。
这样换传感器只改输入解析，决策逻辑复用。

用法：
    obs = ObstacleField.from_depth(depth_m, fov_deg=86)
    cmd = AvoidancePolicy().decide(obs, desired_linear=0.3, desired_angular=0.0)
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

# 扇区编号：从左到右
SECTORS = ("far_left", "left", "center", "right", "far_right")


@dataclass
class ObstacleField:
    """5 个扇区的最近障碍距离（米）。inf 表示无障碍。"""

    distances: Dict[str, float] = field(
        default_factory=lambda: {s: float("inf") for s in SECTORS}
    )
    # 扇区边界（相对正前方的角度，度），左正右负
    sector_bounds: Tuple[float, ...] = (-90, -45, -15, 15, 45, 90)

    def min_distance(self) -> float:
        return min(self.distances.values())

    def to_dict(self) -> Dict:
        return {k: (round(v, 2) if math.isfinite(v) else None) for k, v in self.distances.items()}

    # ------------------------------------------------------------------ 输入解析

    @classmethod
    def from_depth(
        cls,
        depth_m: np.ndarray,
        fov_deg: float = 86.0,
        rows: Tuple[float, float] = (0.35, 0.75),
        min_valid_ratio: float = 0.02,
    ) -> "ObstacleField":
        """从深度图构建。

        depth_m: float32 米制深度图，NaN/0 表示无效
        fov_deg: 水平视场角
        rows: 只看图像的这个高度范围（避开天花板和地面）
        """
        if depth_m is None or depth_m.size == 0:
            return cls()

        h, w = depth_m.shape
        r0, r1 = int(h * rows[0]), int(h * rows[1])
        band = depth_m[r0:r1, :]

        # 逐列取最近有效距离
        with np.errstate(all="ignore"):
            col_min = np.nanmin(np.where(np.isfinite(band) & (band > 0.05), band, np.nan), axis=0)

        # 列 -> 角度（图像中心是正前方）
        xs = np.arange(w, dtype=np.float64)
        angles = (xs - w / 2.0) / (w / 2.0) * (fov_deg / 2.0)  # 左负右正

        bounds = (-90, -45, -15, 15, 45, 90)
        distances = {}
        for i, name in enumerate(SECTORS):
            lo, hi = bounds[i], bounds[i + 1]
            m = (angles >= lo) & (angles < hi) & np.isfinite(col_min)
            if m.sum() < max(1, int(w * min_valid_ratio)):
                distances[name] = float("inf")
            else:
                distances[name] = float(np.min(col_min[m]))

        return cls(distances=distances, sector_bounds=bounds)

    @classmethod
    def from_scan(
        cls,
        ranges: Sequence[float],
        angle_min_deg: float = -180.0,
        angle_increment_deg: float = 1.0,
    ) -> "ObstacleField":
        """从激光雷达扫描构建（LaserScan 的 ranges 数组）。"""
        r = np.asarray(ranges, dtype=np.float64)
        r[~np.isfinite(r)] = np.inf
        angles = angle_min_deg + np.arange(len(r)) * angle_increment_deg

        bounds = (-90, -45, -15, 15, 45, 90)
        distances = {}
        for i, name in enumerate(SECTORS):
            lo, hi = bounds[i], bounds[i + 1]
            m = (angles >= lo) & (angles < hi)
            distances[name] = float(np.min(r[m])) if m.any() else float("inf")
        return cls(distances=distances, sector_bounds=bounds)

    @classmethod
    def simulated(cls, front: float = 2.0, left: float = 2.0, right: float = 2.0) -> "ObstacleField":
        """调试用的模拟障碍场。"""
        return cls(distances={
            "far_left": left + 0.5,
            "left": left,
            "center": front,
            "right": right,
            "far_right": right + 0.5,
        })


@dataclass
class AvoidConfig:
    stop_distance: float = 0.45      # 近于这个距离就停
    slow_distance: float = 0.90      # 近于这个距离就减速
    turn_clear: float = 1.20         # 侧面至少要有这么空才敢往那边转
    turn_speed: float = 0.6          # 转向速度
    slow_factor: float = 0.45        # 减速时的速度系数
    reverse_speed: float = -0.15     # 两侧都堵死时后退


@dataclass
class AvoidDecision:
    linear_x: float
    angular_z: float
    reason: str
    blocked: bool = False

    def to_dict(self) -> Dict:
        return {
            "linear_x": round(self.linear_x, 3),
            "angular_z": round(self.angular_z, 3),
            "blocked": self.blocked,
            "reason": self.reason,
        }


class AvoidancePolicy:
    """根据障碍场修正速度指令。"""

    def __init__(self, config: Optional[AvoidConfig] = None) -> None:
        self.config = config or AvoidConfig()

    def decide(
        self,
        obs: ObstacleField,
        desired_linear: float = 0.0,
        desired_angular: float = 0.0,
    ) -> AvoidDecision:
        cfg = self.config
        d = obs.distances
        front = d["center"]
        left_clear = min(d["left"], d["far_left"])
        right_clear = min(d["right"], d["far_right"])

        # ---- 前方有障碍 ----
        if front < cfg.stop_distance:
            # 停住，然后往空的一侧转
            if left_clear > right_clear and left_clear > cfg.turn_clear:
                return AvoidDecision(0.0, cfg.turn_speed, f"前方 {front:.2f}m 堵塞，左转避让", blocked=True)
            if right_clear > cfg.turn_clear:
                return AvoidDecision(0.0, -cfg.turn_speed, f"前方 {front:.2f}m 堵塞，右转避让", blocked=True)
            # 两侧都不够空 -> 后退
            return AvoidDecision(cfg.reverse_speed, 0.0, f"前方 {front:.2f}m 堵塞且两侧无路，后退", blocked=True)

        if front < cfg.slow_distance:
            # 减速前进，同时轻微修正方向
            ang = desired_angular
            if left_clear > right_clear + 0.2:
                ang += 0.25
            elif right_clear > left_clear + 0.2:
                ang -= 0.25
            return AvoidDecision(
                desired_linear * cfg.slow_factor, ang,
                f"前方 {front:.2f}m 有障碍，减速",
            )

        # ---- 侧面有障碍，但前方通畅 ----
        ang = desired_angular
        note = "前方通畅"
        if d["left"] < cfg.stop_distance and ang > 0:
            ang = 0.0
            note = f"左侧 {d['left']:.2f}m 有障碍，取消左转"
        if d["right"] < cfg.stop_distance and ang < 0:
            ang = 0.0
            note = f"右侧 {d['right']:.2f}m 有障碍，取消右转"

        return AvoidDecision(desired_linear, ang, note)
