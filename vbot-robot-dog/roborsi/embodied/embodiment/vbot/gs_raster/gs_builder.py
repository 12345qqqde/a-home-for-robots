"""把双目深度 + 颜色、激光雷达点云转成 3D 高斯（16 float/个）。

高斯参数布局（与 raster.c 一致）：
  [0..2] mean, [3..5] scale, [6..9] quaternion(wxyz), [10..12] rgb, [13] opacity

尺度选择：让相邻高斯在表面上刚好接上，不留缝也不重叠太多
    r = 深度 × 角分辨率 × k
颜色：双目用左目像素；激光雷达点投影到左目取色，取不到则按高度着色
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np


def _quat_identity(n: int) -> np.ndarray:
    q = np.zeros((n, 4), dtype=np.float32)
    q[:, 0] = 1.0
    return q


def gaussians_from_stereo(depth: np.ndarray, rgb: np.ndarray,
                          f_px: float, cx: float, cy: float,
                          cam_pos: np.ndarray, cam_R: np.ndarray,
                          stride: int = 3, max_depth: float = 5.0,
                          k_scale: float = 1.6) -> np.ndarray:
    """双目深度图 → 高斯。depth/rgb 都是 H×W(×3)，cam_R 是 MuJoCo 相机旋转（列向量）。

    MuJoCo 相机朝 -Z，本光栅化器约定朝 +Z，所以 Z 取反。
    """
    H, W = depth.shape
    ys, xs = np.mgrid[0:H:stride, 0:W:stride]
    z = depth[ys, xs]
    ok = np.isfinite(z) & (z > 0.1) & (z < max_depth)
    if not ok.any():
        return np.zeros((0, 16), dtype=np.float32)
    ys, xs, z = ys[ok], xs[ok], z[ok]

    # 像素 → 相机坐标（MuJoCo 约定：x 右, y 下, z 前为负）
    xc = (xs - cx) / f_px * z
    yc = (ys - cy) / f_px * z
    zc = -z
    pc = np.stack([xc, yc, zc], axis=1)                 # 相机系
    pw = (pc @ cam_R.T) + cam_pos                       # 世界系

    n = len(pw)
    g = np.zeros((n, 16), dtype=np.float32)
    g[:, 0:3] = pw
    ang = stride / f_px                                  # 相邻采样对应的角分辨率
    g[:, 3:6] = np.maximum(0.01, (z * ang * k_scale))[:, None]
    g[:, 6:10] = _quat_identity(n)
    g[:, 10:13] = rgb[ys, xs].astype(np.float32) / 255.0
    g[:, 13] = 0.92
    return g


def gaussians_from_lidar(points: np.ndarray, rgb_img: Optional[np.ndarray],
                         f_px: float, cx: float, cy: float,
                         cam_pos: np.ndarray, cam_R: np.ndarray,
                         k_scale: float = 1.8) -> np.ndarray:
    """激光雷达点 → 高斯。颜色投影到左目取；取不到按高度着色。"""
    if points is None or len(points) == 0:
        return np.zeros((0, 16), dtype=np.float32)
    pw = points[:, :3].astype(np.float32)
    d = points[:, 3].astype(np.float32) if points.shape[1] > 3 else np.full(len(pw), 2.0, np.float32)
    n = len(pw)
    g = np.zeros((n, 16), dtype=np.float32)
    g[:, 0:3] = pw
    g[:, 3:6] = np.maximum(0.015, (d * 0.012 * k_scale))[:, None]
    g[:, 6:10] = _quat_identity(n)
    g[:, 13] = 0.85

    if rgb_img is not None:
        H, W = rgb_img.shape[:2]
        pc = (pw - cam_pos) @ cam_R          # 世界 → 相机（cam_R 列向量）
        zc = -pc[:, 2]
        front = zc > 0.05
        u = (f_px * pc[:, 0] / np.maximum(zc, 1e-3) + cx).astype(int)
        v = (f_px * pc[:, 1] / np.maximum(zc, 1e-3) + cy).astype(int)
        inside = front & (u >= 0) & (u < W) & (v >= 0) & (v < H)
        col = np.zeros((n, 3), dtype=np.float32)
        col[inside] = rgb_img[v[inside], u[inside]].astype(np.float32) / 255.0
        # 取不到颜色的按高度上色（灰阶）
        if (~inside).any():
            hz = pw[~inside, 2]
            col[~inside] = np.clip(0.35 + hz[:, None] * 0.4, 0.2, 0.9)
        g[:, 10:13] = col
    else:
        g[:, 10:13] = 0.6
    return g


def view_matrix(cam_pos: np.ndarray, cam_R: np.ndarray) -> np.ndarray:
    """MuJoCo 相机（朝 -Z）→ 光栅化器约定（朝 +Z）的 W2C 3x4。"""
    R = cam_R.copy()
    R[:, 2] *= -1.0                      # Z 取反
    W2C = np.zeros((3, 4), dtype=np.float32)
    W2C[:, :3] = R.T
    W2C[:, 3] = -(R.T @ cam_pos)
    return W2C
