"""深度增强：原生深度与学习重建深度的分区域融合。

思路
----
D435 的原生深度延迟低、尺度准，但反光和弱纹理区域会出空洞。
BridgeDepth 这类学习式重建能补上反光区域，但整体延迟高、尺度可能有偏。
两者不是二选一，而是逐像素按一致性分配权重：

* 两路都有效且差异小 → 采信原生（延迟低）
* 两路都有效但差异大 → 采信重建（抗反光）
* 只有重建有效 → 用重建补洞，置信度打折
* 两路都无效 → 置信度 0，由下游剔除
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class FusionResult:
    depth: np.ndarray
    confidence: np.ndarray
    hole_fraction: float
    native_fraction: float
    learned_fraction: float


def _sanitize(depth: np.ndarray) -> np.ndarray:
    d = np.asarray(depth, dtype=np.float32)
    valid = np.isfinite(d) & (d > 1e-4)
    out = np.full(d.shape, np.nan, dtype=np.float32)
    out[valid] = d[valid]
    return out


def fuse_depth(
    native: np.ndarray,
    learned: np.ndarray,
    *,
    consistency_threshold: float = 0.02,
    conf_agree: float = 0.95,
    conf_native_only: float = 0.85,
    conf_learned_used: float = 0.70,
    conf_learned_only: float = 0.50,
) -> FusionResult:
    """逐像素融合两路深度，返回融合深度与逐像素置信度。"""
    native = _sanitize(native)
    learned = _sanitize(learned)

    both = np.isfinite(native) & np.isfinite(learned)
    rel = np.full(native.shape, np.inf, dtype=np.float32)
    np.divide(
        np.abs(native - learned),
        np.maximum(np.abs(learned), 1e-6),
        out=rel,
        where=both,
    )
    use_learned = both & (rel > consistency_threshold)
    agree = both & ~use_learned
    native_only = np.isfinite(native) & ~np.isfinite(learned)
    learned_only = ~np.isfinite(native) & np.isfinite(learned)

    fused = np.full(native.shape, np.nan, dtype=np.float32)
    fused[agree] = native[agree]
    fused[use_learned] = learned[use_learned]
    fused[native_only] = native[native_only]
    fused[learned_only] = learned[learned_only]

    conf = np.zeros(native.shape, dtype=np.float32)
    conf[agree] = conf_agree
    conf[use_learned] = conf_learned_used
    conf[native_only] = conf_native_only
    conf[learned_only] = conf_learned_only

    total = float(native.size)
    hole = float(np.count_nonzero(~np.isfinite(fused))) / max(total, 1.0)
    return FusionResult(
        depth=fused,
        confidence=conf,
        hole_fraction=hole,
        native_fraction=float(np.count_nonzero(native_only)) / max(total, 1.0),
        learned_fraction=float(np.count_nonzero(use_learned | learned_only)) / max(total, 1.0),
    )


class TemporalFilter:
    """时域 IIR + 空洞 persistence。

    IIR 平滑帧间噪声，persistence 在短暂空洞里保留上一帧的值，
    两者都跳过深度为 0 或 NaN 的像素，避免把洞算进平均。
    """

    def __init__(self, alpha: float = 0.30, persistence: int = 3) -> None:
        self.alpha = float(alpha)
        self.persistence = int(persistence)
        self._state: np.ndarray | None = None
        self._age: np.ndarray | None = None

    def reset(self) -> None:
        self._state = None
        self._age = None

    def apply(self, depth: np.ndarray) -> np.ndarray:
        d = _sanitize(depth)

        if self._state is None:
            self._state = d.copy()
            self._age = np.where(np.isfinite(d), 0, self.persistence).astype(np.int32)
            return self._state.copy()

        state = self._state
        age = self._age

        valid = np.isfinite(d)
        state[valid] = self.alpha * d[valid] + (1.0 - self.alpha) * np.where(
            np.isfinite(state[valid]), state[valid], d[valid]
        )
        age[valid] = 0

        hole = ~valid
        keep = hole & (age < self.persistence)
        state[keep] = state[keep]
        age[keep] += 1

        drop = hole & ~keep
        state[drop] = np.nan

        return state.copy()

    @property
    def is_initialized(self) -> bool:
        return self._state is not None
