"""高斯占据概率体：把激光雷达命中点当高斯分布做核密度估计。

和现有硬阈值栅格（0/1/2）的区别：
  硬栅格   一个格子要么占要么空，射线只在命中点标一格，
           漏标就会在墙上留洞（之前 slalom/maze 就是这么被坑的）
  高斯体   每个命中点是**一个高斯分布**：
             沿射线方向 σ_r = 测距噪声（约 2cm）
             垂直射线方向 σ_θ = 距离 × 角分辨率（越远越糊）
           多个点叠加后得到**连续的占据概率**，墙是连续的一片而不是散点

注意：这不是 3D Gaussian Splatting（那需要可微渲染 + 训练，无法实时）。
这是把不确定度显式建模进占据估计的核密度方法。
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

import numpy as np


class GaussianVoxelMap:
    """3D 体素占据概率（对数几率累积，可衰减）。"""

    def __init__(self, x_min: float, y_min: float, x_max: float, y_max: float,
                 res: float = 0.10, z_min: float = -0.05, z_max: float = 1.05,
                 sigma_range: float = 0.02, ang_res_deg: float = 1.5) -> None:
        self.x_min, self.y_min = x_min, y_min
        self.res = res
        self.nx = int(round((x_max - x_min) / res))
        self.ny = int(round((y_max - y_min) / res))
        self.z_min, self.z_max = z_min, z_max
        self.nz = int(round((z_max - z_min) / res))
        self.sigma_range = sigma_range
        self.ang_res = math.radians(ang_res_deg)
        self.occ = np.zeros((self.nz, self.ny, self.nx), dtype=np.float32)
        self.free = np.zeros((self.nz, self.ny, self.nx), dtype=np.float32)
        self.count = 0

    # ---------- 坐标 ----------
    def to_cell(self, x: float, y: float, z: float) -> Tuple[int, int, int]:
        return (int((z - self.z_min) / self.res),
                int((y - self.y_min) / self.res),
                int((x - self.x_min) / self.res))

    # ---------- 累积 ----------
    def add_hit(self, ox: float, oy: float, oz: float,
                hx: float, hy: float, hz: float, dist: float,
                weight: float = 1.0) -> None:
        """一个命中点 → 沿射线方向拉长的高斯核（距离噪声 + 角分辨率）。"""
        # 核大小：沿射线 σ_r，垂直射线 σ_t = 距离 × 角分辨率
        s_r = max(self.sigma_range, 0.01)
        s_t = max(0.02, dist * self.ang_res)
        s = max(s_r, s_t)
        r = int(math.ceil(2.5 * s / self.res))
        cz, cy, cx = self.to_cell(hx, hy, hz)
        for dz in range(-r, r + 1):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    zz, yy, xx = cz + dz, cy + dy, cx + dx
                    if not (0 <= zz < self.nz and 0 <= yy < self.ny and 0 <= xx < self.nx):
                        continue
                    wx = self.x_min + (xx + 0.5) * self.res
                    wy = self.y_min + (yy + 0.5) * self.res
                    wz = self.z_min + (zz + 0.5) * self.res
                    # 到命中点的距离（世界坐标）
                    d2 = ((wx - hx) ** 2 + (wy - hy) ** 2 + (wz - hz) ** 2)
                    k = math.exp(-0.5 * d2 / (s * s))
                    if k > 1e-3:
                        self.occ[zz, yy, xx] += weight * k
        self.count += 1

    def add_free_ray(self, ox: float, oy: float, oz: float,
                     hx: float, hy: float, hz: float, steps: int = 24) -> None:
        """射线穿过的空间标为"空"（降低占据概率）。"""
        for i in range(steps):
            t = (i + 0.5) / steps
            x = ox + (hx - ox) * t
            y = oy + (hy - oy) * t
            z = oz + (hz - oz) * t
            cz, cy, cx = self.to_cell(x, y, z)
            if 0 <= cz < self.nz and 0 <= cy < self.ny and 0 <= cx < self.nx:
                self.free[cz, cy, cx] += 1.0

    # ---------- 概率 ----------
    def probability(self) -> np.ndarray:
        """占据概率 0..1（占据证据 vs 空闲证据的 logistic）。"""
        return 1.0 - 1.0 / (1.0 + np.exp(1.2 * (self.occ - 0.35 * self.free)))

    def topdown(self, z_lo: float = 0.0, z_hi: float = 0.6) -> np.ndarray:
        """俯视切片：取该高度范围内最大占据概率（2D）。"""
        a = int((z_lo - self.z_min) / self.res)
        b = int((z_hi - self.z_min) / self.res)
        a, b = max(0, a), min(self.nz, max(a + 1, b))
        return self.probability()[a:b].max(axis=0)

    def stats(self) -> dict:
        p = self.probability()
        return {
            "voxels": int(p.size),
            "hits": self.count,
            "occupied_voxels": int((p > 0.7).sum()),
            "free_voxels": int((p < 0.3).sum()),
            "res": self.res,
            "dims": [self.nz, self.ny, self.nx],
        }
