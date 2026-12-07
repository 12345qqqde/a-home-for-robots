"""量子采样增广：用 metis CIM 的量子采样给 ACT 训练数据做增广。

为什么量子采样能增广：
  量子退火器/CIM 采样的是玻尔兹曼分布 P(s) ∝ exp(-E(s)/T)，
  天然偏向低能量（高质量）状态，同时保留多样性。
  经典随机采样只能均匀探索，量子采样能在「高质量 + 多样」之间取得更好平衡。

在 ACT 训练里的位置：
  演示轨迹 → 特征编码成 QUBO → 量子采样生成新样本 → ACT 训练

  量子采样不直接生成图像，而是：
    * 动作轨迹增广：在动作隐空间采样，生成平滑且多样的动作序列
    * 关键帧选择：从演示里挑最具代表性的帧组合
    * 数据配比优化：决定各类样本的采样权重

用法：
    from robot_quantum.quantum_augment import QuantumAugmenter
    aug = QuantumAugmenter(api_key=os.environ["METIS_API_KEY"])
    new_trajs = aug.augment_trajectories(trajs, n_new=20)
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .metis_backend import check_cim_limits


@dataclass
class Trajectory:
    """一条演示轨迹。"""

    observations: np.ndarray      # (T, obs_dim) 观测/状态
    actions: np.ndarray           # (T, act_dim) 动作
    images: Optional[np.ndarray] = None   # (T, H, W, C) 可选
    meta: Dict = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.actions)

    @property
    def obs_dim(self) -> int:
        return self.observations.shape[-1]

    @property
    def act_dim(self) -> int:
        return self.actions.shape[-1]


@dataclass
class AugmentConfig:
    """增广配置。"""

    n_bits: int = 8              # 每个动作维度量化的比特数
    chunk_size: int = 8          # 动作 chunk 长度（ACT 的 chunk）
    n_new: int = 20              # 生成多少条新轨迹
    temperature: float = 1.0     # 采样温度（越大越多样）
    smooth_weight: float = 0.5   # 平滑性权重（惩罚相邻帧跳变）
    diversity_weight: float = 0.3  # 多样性权重（惩罚与原样本太像）
    seed: Optional[int] = None


class QuantumAugmenter:
    """量子采样增广器。

    核心思路：
      1. 把动作轨迹的每个 chunk 编码成 QUBO
         - 一次项：贴合原演示（保真）
         - 二次项：相邻时间步平滑（连贯）
      2. 提交到 CIM 量子采样
      3. 解码回动作空间

    量子采样的价值：它在低能量区域（平滑 + 保真）采样，
    比高斯噪声更「像真实演示」，同时保持多样性。
    """

    def __init__(self, api_key: Optional[str] = None, tier: str = "fast") -> None:
        self.api_key = api_key or os.environ.get("METIS_API_KEY", "")
        self.tier = tier
        self._task_ids: List[str] = []

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    # ------------------------------------------------------------------ 编码

    def build_chunk_qubo(
        self,
        target: np.ndarray,
        prev: Optional[np.ndarray] = None,
        cfg: Optional[AugmentConfig] = None,
    ) -> Tuple[np.ndarray, Dict]:
        """把一个动作 chunk 编码成 QUBO。

        Args:
            target: (chunk, act_dim) 目标动作
            prev: (act_dim,) 上一个 chunk 的末帧，用于保证衔接平滑
            cfg: 配置

        变量：x[t][d][b] = 第 t 帧第 d 维的第 b 个比特
        """
        cfg = cfg or AugmentConfig()
        T, D = target.shape
        nb = cfg.n_bits
        n_vars = T * D * nb

        def var(t: int, d: int, b: int) -> int:
            return (t * D + d) * nb + b

        # 量化目标到 [0, 2^nb - 1]
        lo = target.min(axis=0, keepdims=True)
        hi = target.max(axis=0, keepdims=True)
        rng = np.maximum(hi - lo, 1e-6)
        norm = (target - lo) / rng                       # (T, D) in [0,1]
        levels = np.round(norm * (2 ** nb - 1)).astype(int)

        Q = np.zeros((n_vars, n_vars), dtype=np.int64)

        def sym(i: int, j: int, v: int) -> None:
            Q[i, j] += v
            Q[j, i] += v

        SCALE = 400  # 定点化系数。太小会让保真项在压缩后失效

        # ---- 一次项：贴合目标值（保真）----
        # 值 = Σ_b 2^b · x_b，代价 = (值 − level)²
        for t in range(T):
            for d in range(D):
                lv = int(levels[t, d])
                for b in range(nb):
                    w = 1 << b
                    # (Σ w·x − lv)² 展开的一次项部分
                    Q[var(t, d, b), var(t, d, b)] += SCALE * (w * w - 2 * w * lv)
                for b1 in range(nb):
                    for b2 in range(b1 + 1, nb):
                        w1, w2 = 1 << b1, 1 << b2
                        sym(var(t, d, b1), var(t, d, b2), SCALE * 2 * w1 * w2)

        # ---- 二次项：相邻时间步平滑 ----
        sm = int(cfg.smooth_weight * SCALE)
        if sm > 0:
            for t in range(T - 1):
                for d in range(D):
                    for b in range(nb):
                        w = 1 << b
                        # 惩罚 |v[t] − v[t+1]|，线性近似：鼓励两帧同比特位一致
                        i, j = var(t, d, b), var(t + 1, d, b)
                        sym(i, j, -sm * w * w)
                        Q[i, i] += sm * w * w // 2
                        Q[j, j] += sm * w * w // 2

        # ---- 与上一 chunk 衔接 ----
        if prev is not None:
            pn = (prev - lo[0]) / rng[0]
            plv = np.round(pn * (2 ** nb - 1)).astype(int)
            for d in range(D):
                for b in range(nb):
                    w = 1 << b
                    Q[var(0, d, b), var(0, d, b)] += sm * (w * w - 2 * w * int(plv[d]))

        info = {
            "n_vars": n_vars, "T": T, "D": D, "nb": nb,
            "lo": lo, "rng": rng, "levels": levels, "scale": SCALE,
        }
        return Q, info

    def decode_chunk(self, x: Sequence[int], info: Dict) -> np.ndarray:
        """把 QUBO 解还原成动作 chunk。"""
        T, D, nb = info["T"], info["D"], info["nb"]
        lo, rng = info["lo"], info["rng"]

        def var(t: int, d: int, b: int) -> int:
            return (t * D + d) * nb + b

        out = np.zeros((T, D))
        for t in range(T):
            for d in range(D):
                v = 0
                for b in range(nb):
                    if x[var(t, d, b)]:
                        v += 1 << b
                out[t, d] = lo[0, d] + v / (2 ** nb - 1) * rng[0, d]
        return out

    # ------------------------------------------------------------------ 采样

    @staticmethod
    def _fit_scale(Q: np.ndarray, info: Dict) -> Tuple[np.ndarray, Dict]:
        """压到 CIM 14 位约束内。

        两个约束都要满足：
          * 元素 ∈ [-8192, 8191]
          * 行和/上三角 ∈ [-8191, 8192]
        """
        lo, hi, ok = check_cim_limits(Q)
        elem_ok = Q.min() >= -8192 and Q.max() <= 8191
        if ok and elem_ok:
            return Q, info
        # 线性压缩：逐步收紧 target 直到同时满足元素范围和行和范围
        m = max(abs(Q.min()), abs(Q.max()), 1)
        for target_max in (8000, 6000, 4000, 2000, 1000, 500):
            factor = target_max / m
            Qs = np.round(Q * factor).astype(np.int64)
            lo2, hi2, ok2 = check_cim_limits(Qs)
            elem2 = Qs.min() >= -8192 and Qs.max() <= 8191
            if ok2 and elem2:
                info = {**info, "compress": round(factor, 8),
                        "orig_range": (int(Q.min()), int(Q.max())),
                        "new_range": (lo2, hi2), "ok": True,
                        "target_max": target_max}
                return Qs, info
        # 兜底：极小系数
        Qs = np.round(Q * (100.0 / m)).astype(np.int64)
        return Qs, {**info, "compress": 100.0 / m, "ok": False}

    # metis CIM 要求 sample_number ∈ [10, 10000]
    MIN_SAMPLES = 10

    def sample(self, Q: np.ndarray, n_samples: int = 1) -> List[List[int]]:
        """调用 metis CIM 量子采样。

        metis 要求 sample_number 在 [10, 10000]，所以至少采 MIN_SAMPLES 个，
        再按需截取。采样结果按能量排序（SDK 返回最低能量的候选）。
        """
        if not self.available:
            raise RuntimeError("未设置 METIS_API_KEY")

        from metis_sdk import Optimizer, Qubo

        req = max(self.MIN_SAMPLES, n_samples)
        opt = Optimizer(api_key=self.api_key)
        results: List[List[int]] = []
        try:
            res = opt.cim(Qubo(Q=Q), level=self.tier, sample_number=req)
            tid = getattr(res, "task_id", "")
            if tid:
                self._task_ids.append(tid)
            vals = np.asarray(res.values)
            if vals.ndim == 1:
                results.append([int(v) for v in vals])
            else:
                for row in vals:
                    results.append([int(v) for v in row])
        finally:
            opt.close()
        return results[:n_samples] if n_samples < len(results) else results

    # ------------------------------------------------------------------ 增广

    def augment_trajectories(
        self,
        trajs: Sequence[Trajectory],
        cfg: Optional[AugmentConfig] = None,
    ) -> Tuple[List[Trajectory], Dict]:
        """对一批演示轨迹做量子采样增广。

        Returns:
            (新轨迹列表, 统计信息)
        """
        cfg = cfg or AugmentConfig()
        if not trajs:
            return [], {"error": "没有输入轨迹"}

        new_trajs: List[Trajectory] = []
        t0 = time.time()

        for k in range(cfg.n_new):
            src = trajs[k % len(trajs)]
            if len(src) < cfg.chunk_size + 1:
                continue
            start = int(np.random.randint(0, len(src) - cfg.chunk_size))
            target = src.actions[start:start + cfg.chunk_size]
            prev = src.actions[start - 1] if start > 0 else None

            Q, info = self.build_chunk_qubo(target, prev, cfg)
            Q, info = self._fit_scale(Q, info)
            try:
                samples = self.sample(Q, n_samples=1)
            except Exception as e:
                return new_trajs, {"error": f"{type(e).__name__}: {e}",
                                   "task_ids": self._task_ids}

            x = samples[0]
            aug_actions = self.decode_chunk(x, info)
            # 观测沿用原轨迹（量子只增广动作）
            new_trajs.append(Trajectory(
                observations=src.observations[start:start + cfg.chunk_size].copy(),
                actions=aug_actions,
                images=(src.images[start:start + cfg.chunk_size].copy()
                        if src.images is not None else None),
                meta={**src.meta, "augmented": True, "source_idx": k % len(trajs),
                      "chunk_start": start},
            ))

        stats = {
            "n_input": len(trajs),
            "n_output": len(new_trajs),
            "n_quantum_tasks": len(self._task_ids),
            "task_ids": list(self._task_ids),
            "elapsed_s": round(time.time() - t0, 2),
            "config": {
                "n_bits": cfg.n_bits, "chunk_size": cfg.chunk_size,
                "smooth_weight": cfg.smooth_weight,
            },
        }
        return new_trajs, stats
