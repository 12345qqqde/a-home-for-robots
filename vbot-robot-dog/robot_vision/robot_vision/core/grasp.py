"""解析法抓取生成与排序。

方块几何已知，不需要通用 6-DoF 抓取网络。
主路：顶面中心下压，夹爪开口沿方块短边。
回落：解析法不可用（倾斜、堆叠、遮挡严重）时由上层切到 GG-CNN2。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .types import Block, Grasp
from .transforms import approach_rotation

Vec3 = Tuple[float, float, float]


@dataclass(frozen=True)
class GraspConfig:
    gripper_max_width: float = 0.080
    width_margin: float = 0.002
    approach_height: float = 0.080
    max_candidates: int = 3
    reach_limit: float = 0.600


def _rot_tuple(m: np.ndarray) -> Tuple[Vec3, Vec3, Vec3]:
    return (
        (float(m[0, 0]), float(m[0, 1]), float(m[0, 2])),
        (float(m[1, 0]), float(m[1, 1]), float(m[1, 2])),
        (float(m[2, 0]), float(m[2, 1]), float(m[2, 2])),
    )


def analytic_grasps(block: Block, cfg: GraspConfig) -> List[Grasp]:
    """由方块位姿生成候选抓取，按可行度从高到低返回。"""
    if not block.graspable:
        return []

    length, width, height = block.size
    cx, cy, cz = block.centroid

    # 抓取点取顶面中心。夹爪指尖到法兰的工具偏移由执行层按 URDF 处理，
    # 这里不把高度加进去，否则下爪位置会浮空。
    position = (cx, cy, cz)
    approach = (0.0, 0.0, -1.0)  # 自上而下

    # 两个候选朝向：夹爪开口沿短边或沿长边
    candidates: List[Grasp] = []
    for tag, span, yaw in (
        ("short", min(length, width), block.yaw),
        ("long", max(length, width), block.yaw + np.pi / 2),
    ):
        need = span + cfg.width_margin
        fits = need <= cfg.gripper_max_width
        score = float(block.confidence)
        if not fits:
            score *= 0.4
        # 可见度低说明可能被压住或遮挡，降权
        score *= 0.5 + 0.5 * float(block.visibility)

        rotation = approach_rotation(approach, yaw)
        candidates.append(
            Grasp(
                position=position,
                rotation=_rot_tuple(rotation),
                width=float(need),
                score=score,
                approach=approach,
                tag=tag,
            )
        )

    candidates.sort(key=lambda g: g.score, reverse=True)
    return candidates[: max(1, cfg.max_candidates)]


def rank_by_reach(
    grasps: Sequence[Grasp],
    camera_to_base: Optional[Tuple[np.ndarray, np.ndarray]] = None,
    reach_limit: float = 0.600,
) -> List[Grasp]:
    """把抓取点转到基座系，剔除超出行程的候选，按评分排序。

    只有在提供了相机到基座的变换时才做行程过滤——行程是基座系的量，
    在相机系里算距离没有物理意义。
    """
    if not grasps:
        return []

    out: List[Grasp] = []
    for g in grasps:
        if camera_to_base is not None:
            r, t = camera_to_base
            p = np.asarray(r, dtype=np.float64) @ np.asarray(g.position, dtype=np.float64) + np.asarray(
                t, dtype=np.float64
            )
            if float(np.linalg.norm(p)) > reach_limit:
                continue
        out.append(g)

    out.sort(key=lambda g: g.score, reverse=True)
    return out


def select_target(blocks: Sequence[Block], target_class: Optional[str] = None) -> Optional[Block]:
    """选目标：指定类别则取该类里置信度最高的，否则取全局最高。"""
    pool = [b for b in blocks if b.graspable]
    if target_class:
        matched = [b for b in pool if b.class_name == target_class]
        pool = matched or pool
    if not pool:
        return None
    return max(pool, key=lambda b: (b.confidence, b.visibility))
