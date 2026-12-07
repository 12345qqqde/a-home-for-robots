"""合成数据：不接硬件也能跑通整条链路。

生成一张桌面深度图（含若干方块）与对应彩色图，
深度里人为加入反光空洞和噪声，用来验证抗干扰逻辑是否真的生效。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np


@dataclass
class SyntheticBlock:
    """合成方块的地面真值，用于和算法输出对比。"""

    center: Tuple[float, float, float]
    size: Tuple[float, float, float]
    yaw: float
    color: Tuple[int, int, int]
    class_name: str


@dataclass
class SyntheticScene:
    color: np.ndarray
    depth: np.ndarray
    depth_learned: np.ndarray
    intrinsics: Tuple[float, float, float, float]
    ground_truth: List[SyntheticBlock]


def _fill_poly(img: np.ndarray, poly: np.ndarray, value) -> np.ndarray:
    """多边形填充。优先用 cv2，没有 cv2 时退回逐行填充。"""
    try:
        import cv2

        cv2.fillPoly(img, [poly.reshape(-1, 1, 2).astype(np.int32)], value)
        return img
    except Exception:  # pragma: no cover
        h, w = img.shape[:2]
        xs, ys = poly[:, 0], poly[:, 1]
        x1, x2 = int(max(0, xs.min())), int(min(w, xs.max() + 1))
        y1, y2 = int(max(0, ys.min())), int(min(h, ys.max() + 1))
        img[y1:y2, x1:x2] = value
        return img


def make_scene(
    width: int = 640,
    height: int = 480,
    seed: int = 7,
    *,
    n_blocks: int = 3,
    table_depth: float = 0.62,
) -> SyntheticScene:
    """生成一帧带方块、噪声与反光空洞的场景。"""
    rng = np.random.default_rng(seed)
    fx = fy = 615.0
    cx, cy = width / 2.0, height / 2.0

    depth = np.full((height, width), table_depth, dtype=np.float32)
    color = np.full((height, width, 3), (72, 74, 78), dtype=np.uint8)
    learned = np.full((height, width), table_depth, dtype=np.float32)

    palette = [
        ((40, 40, 220), "red"),
        ((60, 190, 70), "green"),
        ((230, 180, 50), "blue"),
    ]
    blocks: List[SyntheticBlock] = []
    margin = 90

    for i in range(n_blocks):
        # 摆在桌面中间偏下的区域，避免出画
        u = rng.uniform(margin, width - margin)
        v = rng.uniform(height * 0.42, height - margin)
        side = rng.uniform(0.035, 0.055)
        height_b = rng.uniform(0.030, 0.055)
        yaw = rng.uniform(0, np.pi)
        rgb, name = palette[i % len(palette)]

        top_z = table_depth - height_b
        scale = fx / top_z

        # 顶面四个角：平面内旋转后再投影到像素
        half = side / 2.0
        local = np.array([[-half, -half], [half, -half], [half, half], [-half, half]])
        rot = np.array([[np.cos(yaw), -np.sin(yaw)], [np.sin(yaw), np.cos(yaw)]])
        top2d = (local @ rot.T) * scale + np.array([u, v])

        # 侧面：取靠下的两个角向下延伸，深度取方块中段
        bottom_pair = top2d[np.argsort(top2d[:, 1])[2:]]
        drop = height_b * fy / top_z
        side_quad = np.array(
            [
                bottom_pair[0],
                bottom_pair[1],
                bottom_pair[1] + np.array([0.0, drop]),
                bottom_pair[0] + np.array([0.0, drop]),
            ]
        )

        color = _fill_poly(color, side_quad.astype(np.int32), tuple(int(c * 0.72) for c in rgb))
        color = _fill_poly(color, top2d.astype(np.int32), rgb)
        depth = _fill_poly(depth, side_quad.astype(np.int32), top_z + height_b * 0.55)
        depth = _fill_poly(depth, top2d.astype(np.int32), top_z)

        blocks.append(
            SyntheticBlock(
                center=((u - cx) * top_z / fx, (v - cy) * top_z / fy, top_z),
                size=(side, side, height_b),
                yaw=float(yaw),
                color=rgb,
                class_name=name,
            )
        )

    # 学习重建通道：补一部分洞，但整体带轻微尺度偏差
    learned = depth * (1.0 + rng.normal(0, 0.006, depth.shape)).astype(np.float32)

    # 人为制造反光空洞（把若干块深度打成 NaN）
    n_holes = 8
    for _ in range(n_holes):
        hx = int(rng.uniform(0, width - 40))
        hy = int(rng.uniform(height * 0.3, height))
        hw = int(rng.uniform(15, 45))
        hh = int(rng.uniform(15, 45))
        depth[hy : hy + hh, hx : hx + hw] = np.nan

    # 深度噪声
    noise = rng.normal(0, 0.0018, depth.shape).astype(np.float32)
    depth = depth + noise
    depth[~np.isfinite(depth)] = np.nan

    return SyntheticScene(
        color=color,
        depth=depth,
        depth_learned=learned,
        intrinsics=(fx, fy, cx, cy),
        ground_truth=blocks,
    )
