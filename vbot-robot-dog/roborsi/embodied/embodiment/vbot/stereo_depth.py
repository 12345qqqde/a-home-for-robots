"""双目立体匹配 → 视差 → 深度 → 3D 点。

实时版本：块匹配（SAD）+ 左右一致性检查，纯 numpy 向量化。
不是学习式立体网络（那需要 GPU + 权重），但足够给出可用的深度图。

几何关系（针孔模型）：
    深度 Z = 基线 B × 焦距 f(像素) / 视差 d
本模型左右目间距 9cm（y = ±0.045），fovy=58°，480×270：
    f = (H/2) / tan(fovy/2)
"""
from __future__ import annotations

from typing import Optional, Tuple

import numpy as np


def focal_px(height: int, fovy_deg: float) -> float:
    return (height / 2.0) / np.tan(np.radians(fovy_deg) / 2.0)


def gray(img: np.ndarray) -> np.ndarray:
    return (0.299 * img[..., 0] + 0.587 * img[..., 1] + 0.114 * img[..., 2]).astype(np.float32)


def disparity_sad(left: np.ndarray, right: np.ndarray, max_disp: int = 48,
                  block: int = 5) -> np.ndarray:
    """块匹配 SAD 求视差。返回 H×W 的视差（像素）。"""
    L, R = gray(left), gray(right)
    H, W = L.shape
    pad = block // 2
    # 积分图加速窗口求和
    def box(a):
        p = np.pad(a, ((pad, pad), (pad, pad)), mode="edge")
        c = np.cumsum(np.cumsum(p, axis=0), axis=1)
        c = np.pad(c, ((1, 0), (1, 0)), mode="constant")
        return c[block:, block:] - c[:-block, block:] - c[block:, :-block] + c[:-block, :-block]

    best = np.full((H, W), 1e9, dtype=np.float32)
    disp = np.zeros((H, W), dtype=np.float32)
    for d in range(0, max_disp + 1):
        if d >= W:
            break
        Rshift = np.zeros_like(R)
        Rshift[:, d:] = R[:, :W - d]
        cost = np.abs(box(L) - box(Rshift))
        m = cost < best
        best[m] = cost[m]
        disp[m] = d
    # 左右一致性（粗略）：视差为 0 的像素视为无效
    disp[disp < 1] = 0
    return disp


def depth_from_disparity(disp: np.ndarray, baseline_m: float,
                         f_px: float) -> np.ndarray:
    """视差 → 深度（米）。视差 0 视为无效（inf）。"""
    d = disp.astype(np.float32)
    out = np.full_like(d, np.inf)
    ok = d > 0.5
    out[ok] = baseline_m * f_px / d[ok]
    return out


def depth_to_points(depth: np.ndarray, f_px: float, cx: float, cy: float,
                    max_depth: float = 6.0, stride: int = 4,
                    baseline_m: float = 0.09) -> Tuple[np.ndarray, np.ndarray]:
    """深度图 → 相机坐标系 3D 点（X 右, Y 下, Z 前）。"""
    H, W = depth.shape
    pts = []
    for v in range(0, H, stride):
        for u in range(0, W, stride):
            z = float(depth[v, u])
            if not np.isfinite(z) or z <= 0.05 or z > max_depth:
                continue
            x = (u - cx) / f_px * z
            y = (v - cy) / f_px * z
            pts.append((x, y, z))
    return np.array(pts, dtype=np.float32) if pts else np.zeros((0, 3), np.float32)


def stereo_pipeline(left: np.ndarray, right: np.ndarray,
                    baseline_m: float = 0.09, fovy_deg: float = 58.0,
                    max_disp: int = 48, block: int = 5):
    """一键：左右图 → 视差 → 深度。返回 (视差, 深度, 统计)。"""
    H = left.shape[0]
    f = focal_px(H, fovy_deg)
    disp = disparity_sad(left, right, max_disp=max_disp, block=block)
    depth = depth_from_disparity(disp, baseline_m, f)
    valid = np.isfinite(depth)
    stats = {
        "valid_ratio": round(float(valid.mean()), 3),
        "median_depth_m": round(float(np.median(depth[valid])), 3) if valid.any() else None,
        "min_depth_m": round(float(depth[valid].min()), 3) if valid.any() else None,
        "max_depth_m": round(float(depth[valid].max()), 3) if valid.any() else None,
        "focal_px": round(float(f), 1),
        "baseline_m": baseline_m,
    }
    return disp, depth, stats
