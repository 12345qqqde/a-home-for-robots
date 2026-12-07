"""metis 量子混合算力后端（真实可用）。

关键约束（从 SDK 源码 `_validation.py` 挖出来的）：
  1. Q 必须是**对称**矩阵
  2. 元素必须是**整数**，范围 [-8192, 8191]
  3. QUBO 转 Ising 后还要 14 位：
       sums = Q.sum(axis=1);  edges = np.triu(Q, k=1)
       lo = min(edges.min(), sums.min());  hi = max(edges.max(), sums.max())
       要求 lo >= -8191 且 hi <= 8192

第 3 条最容易被忽略——**行和也要在范围内**。惩罚项 (Σx−1)² 展开后
每行的二次项累加会让行和达到 4·pen 以上，所以 pen 和 scale 都要压小。

用法：
    from robot_quantum.metis_backend import solve_tsp_quantum
    order, length, info = solve_tsp_quantum(points, api_key=os.environ["METIS_API_KEY"])
"""
from __future__ import annotations

import itertools
import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


# ---------------------------------------------------------------- 约束检查


Q_LIMIT_LO = -8191
Q_LIMIT_HI = 8192
ELEMENT_LO = -8192
ELEMENT_HI = 8191


def check_cim_limits(Q: np.ndarray) -> Tuple[int, int, bool]:
    """检查 Q 是否满足 CIM 的 14 位约束。返回 (lo, hi, ok)。"""
    if not np.array_equal(Q, Q.T):
        return 0, 0, False
    if Q.min() < ELEMENT_LO or Q.max() > ELEMENT_HI:
        return int(Q.min()), int(Q.max()), False
    sums = Q.sum(axis=1)
    edges = np.triu(Q, k=1)
    lo = int(min(edges.min(), sums.min()))
    hi = int(max(edges.max(), sums.max()))
    return lo, hi, (lo >= Q_LIMIT_LO and hi <= Q_LIMIT_HI)


# ---------------------------------------------------------------- TSP 建模


def build_tsp_cim(
    dist: np.ndarray,
    scale: Optional[int] = None,
    pen_ratio: float = 2.0,
) -> Tuple[np.ndarray, int, int, Dict]:
    """位置编码 TSP，自动选 scale 满足 14 位约束。

    位置编码天然消除子环：每个地点恰好一个位置、每个位置恰好一个地点，
    解必然是哈密顿回路。

    Returns:
        (Q, scale, penalty, info)
    """
    n = len(dist)
    d0 = np.asarray(dist, dtype=np.float64)

    def var(u: int, j: int) -> int:
        return u * n + j

    def build(s: int, ratio: float) -> Tuple[np.ndarray, int]:
        d = np.round(d0 * s).astype(np.int64)
        pen = max(2, int(d.max() * ratio))
        Q = np.zeros((n * n, n * n), dtype=np.int64)

        def sym(i: int, j: int, v: int) -> None:
            Q[i, j] += v
            Q[j, i] += v

        def exactly_one(idx: Sequence[int]) -> None:
            for i in idx:
                Q[i, i] += pen * (1 - 2)
            for a, b in itertools.combinations(idx, 2):
                sym(a, b, pen)

        for u in range(n):
            exactly_one([var(u, j) for j in range(n)])
        for j in range(n):
            exactly_one([var(u, j) for u in range(n)])
        for j in range(n):
            jn = (j + 1) % n
            for u in range(n):
                for v in range(n):
                    if u != v:
                        sym(var(u, j), var(v, jn), int(d[u, v]))
        return Q, pen

    if scale is not None:
        Q, pen = build(scale, pen_ratio)
        lo, hi, ok = check_cim_limits(Q)
        return Q, scale, pen, {"lo": lo, "hi": hi, "ok": ok, "n": n}

    # 自动搜索最大可用 scale（分辨率最高）
    for s in range(1500, 4, -5):
        for ratio in (pen_ratio, 1.5, 3.0, 1.2, 4.0):
            Q, pen = build(s, ratio)
            lo, hi, ok = check_cim_limits(Q)
            if ok:
                return Q, s, pen, {
                    "lo": lo, "hi": hi, "ok": True, "n": n,
                    "resolution_mm": round(1000.0 / s, 2),
                    "pen_ratio": ratio,
                }
    raise ValueError(f"n={n} 时找不到满足 14 位约束的 scale")


def decode_tsp_cim(x: Sequence[int], n: int) -> Optional[List[int]]:
    """从位置编码解还原访问顺序。"""
    def var(u: int, j: int) -> int:
        return u * n + j

    order = [-1] * n
    for u in range(n):
        for j in range(n):
            if x[var(u, j)]:
                order[j] = u
                break
    return order if -1 not in order else None


# ---------------------------------------------------------------- 求解


@dataclass
class QuantumResult:
    order: Optional[List[int]]
    length: float
    energy: float
    task_id: str
    elapsed_s: float
    n_vars: int
    scale: int
    penalty: int
    tier: str = "fast"
    meta: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "order": self.order,
            "length": round(self.length, 4) if self.length < 1e18 else None,
            "energy": round(self.energy, 4),
            "task_id": self.task_id,
            "elapsed_s": round(self.elapsed_s, 2),
            "n_vars": self.n_vars,
            "scale": self.scale,
            "penalty": self.penalty,
            "tier": self.tier,
            "meta": self.meta,
        }


def solve_tsp_quantum(
    points: Sequence[Tuple[float, float]],
    api_key: Optional[str] = None,
    tier: str = "fast",
    scale: Optional[int] = None,
    dist: Optional[np.ndarray] = None,
) -> QuantumResult:
    """用 metis CIM 量子算力求解 TSP。

    Args:
        points: 巡检点坐标
        api_key: metis API key，默认读 METIS_API_KEY
        tier: "fast"（10 次采样）或 "ultra"（高质量，1 次额度）
        scale: 定点化倍数，None 时自动选最大可用值
        dist: 距离矩阵，None 时用欧氏距离

    Returns:
        QuantumResult
    """
    from metis_sdk import Optimizer, Qubo  # 延迟导入，没装 SDK 也能用经典后端

    key = api_key or os.environ.get("METIS_API_KEY")
    if not key:
        raise RuntimeError(
            "未设置 METIS_API_KEY。到 https://metis.quantsparkle.cn/console/api-keys 生成。"
        )

    n = len(points)
    if dist is None:
        p = np.asarray(points, dtype=np.float64)
        diff = p[:, None, :] - p[None, :, :]
        dist = np.sqrt((diff ** 2).sum(axis=-1))

    Q, s, pen, info = build_tsp_cim(dist, scale)
    if not info.get("ok"):
        raise ValueError(f"Q 不满足 CIM 约束: {info}")

    t0 = time.perf_counter()
    opt = Optimizer(api_key=key)
    try:
        res = opt.cim(Qubo(Q=Q), level=tier)
    finally:
        opt.close()
    elapsed = time.perf_counter() - t0

    x = [int(v) for v in np.asarray(res.values).ravel()]
    order = decode_tsp_cim(x, n)

    length = float("inf")
    if order is not None:
        total = 0.0
        for j in range(n):
            u, v = order[j], order[(j + 1) % n]
            total += float(dist[u, v])
        length = total

    return QuantumResult(
        order=order,
        length=length,
        energy=float(res.energy),
        task_id=getattr(res, "task_id", ""),
        elapsed_s=elapsed,
        n_vars=Q.shape[0],
        scale=s,
        penalty=pen,
        tier=tier,
        meta=info,
    )


def solve_assignment_quantum(
    cost: Sequence[Sequence[float]],
    api_key: Optional[str] = None,
    tier: str = "fast",
) -> Dict:
    """用 metis CIM 求解任务分配问题。"""
    import itertools as it

    from metis_sdk import Optimizer, Qubo

    key = api_key or os.environ.get("METIS_API_KEY")
    if not key:
        raise RuntimeError("未设置 METIS_API_KEY")

    c = np.asarray(cost, dtype=np.float64)
    n, m = c.shape

    def var(u: int, k: int) -> int:
        return u * m + k

    def build(s: int) -> Tuple[np.ndarray, int]:
        ci = np.round(c * s).astype(np.int64)
        pen = max(2, int(ci.max() * 2))
        Q = np.zeros((n * m, n * m), dtype=np.int64)
        for u in range(n):
            idx = [var(u, k) for k in range(m)]
            for i in idx:
                Q[i, i] += pen * (1 - 2)
            for a, b in it.combinations(idx, 2):
                Q[a, b] += pen
                Q[b, a] += pen
        for u in range(n):
            for k in range(m):
                Q[var(u, k), var(u, k)] += int(ci[u, k])
        return Q, pen

    chosen = None
    for s in range(1500, 4, -5):
        Q, pen = build(s)
        lo, hi, ok = check_cim_limits(Q)
        if ok:
            chosen = (s, Q, pen)
            break
    if chosen is None:
        raise ValueError("找不到满足约束的 scale")
    s, Q, pen = chosen

    opt = Optimizer(api_key=key)
    try:
        res = opt.cim(Qubo(Q=Q), level=tier)
    finally:
        opt.close()

    x = [int(v) for v in np.asarray(res.values).ravel()]
    assign = [-1] * n
    for u in range(n):
        for k in range(m):
            if x[var(u, k)]:
                assign[u] = k
                break
    total = sum(c[u][assign[u]] for u in range(n) if assign[u] >= 0)
    return {
        "assignment": assign,
        "total_cost": round(float(total), 3),
        "energy": float(res.energy),
        "task_id": getattr(res, "task_id", ""),
        "scale": s,
        "penalty": pen,
    }
