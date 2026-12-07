"""求解器后端：经典基线 + metis 量子混合平台。

metis 的 API 细节需要凭证才能确认，所以这里做成可插拔：
  * 经典后端（bruteforce / greedy / annealing）—— 现在就能跑
  * metis 后端 —— 凭证到位后填 `_submit_metis`

用法：
    from robot_quantum.solvers import solve
    x, energy, info = solve(qubo, backend="annealing")
    x, energy, info = solve(qubo, backend="metis")     # 需要 METIS_API_KEY
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .qubo import QUBO, solve_bruteforce, solve_greedy, solve_simulated_annealing


@dataclass
class SolveResult:
    """求解结果。"""

    x: List[int]
    energy: float
    backend: str
    elapsed_ms: float
    n_vars: int
    meta: Dict = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {
            "energy": round(self.energy, 6),
            "backend": self.backend,
            "elapsed_ms": round(self.elapsed_ms, 2),
            "n_vars": self.n_vars,
            "x": "".join(str(b) for b in self.x),
            "meta": self.meta,
        }


# ---------------------------------------------------------------- 经典后端


def _run_classic(q: QUBO, backend: str, seed: Optional[int]) -> Tuple[List[int], float]:
    if backend == "bruteforce":
        if q.n > 22:
            raise ValueError(f"变量太多 ({q.n} > 22)，穷举不可行")
        return solve_bruteforce(q)
    if backend == "greedy":
        return solve_greedy(q, seed=seed)
    if backend == "annealing":
        return solve_simulated_annealing(q, sweeps=800, restarts=20, seed=seed)
    raise ValueError(f"未知经典后端 {backend!r}")


# ---------------------------------------------------------------- metis


class MetisClient:
    """metis 量子混合算力平台客户端（CIM 相干光量子计算机）。

    平台：https://metis.quantsparkle.cn/
    DDC2026 专区：https://quantsparkle.cn/events/ddc2026/
    SDK：pip install "metis-sdk @ https://metis.quantsparkle.cn/sdk/v0.1.2"

    重要约束（从 SDK `_validation.py` 源码挖出）：
      * Q 必须**对称**
      * 元素必须是**整数**，范围 [-8192, 8191]
      * QUBO 转 Ising 后还要 14 位：行和与上三角都要在 [-8191, 8192]

    第三条最容易漏——惩罚项让行和达到 4·pen 以上，pen 和 scale 都要压小。
    所以 TSP 用位置编码 + 自动搜 scale，详见 `metis_backend.py`。
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        tier: str = "fast",
        endpoint: str = "https://metis.quantsparkle.cn",
    ) -> None:
        self.api_key = api_key or os.environ.get("METIS_API_KEY", "")
        self.tier = tier          # fast | ultra
        self.endpoint = endpoint

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def solve_qubo(self, Q: np.ndarray) -> SolveResult:
        """提交一个对称整数 Q 矩阵到 CIM。

        Q 必须已经满足 CIM 约束（用 `metis_backend.check_cim_limits` 检查）。
        """
        from .metis_backend import check_cim_limits

        if not self.available:
            raise RuntimeError(
                "未设置 METIS_API_KEY。到黑客松工作台领取量子算力券，"
                "在 https://metis.quantsparkle.cn/console/api-keys 生成 key。"
            )
        lo, hi, ok = check_cim_limits(Q)
        if not ok:
            raise ValueError(f"Q 不满足 CIM 14 位约束: 范围 [{lo}, {hi}]")

        from metis_sdk import Optimizer, Qubo

        t0 = time.perf_counter()
        opt = Optimizer(api_key=self.api_key, endpoint=self.endpoint)
        try:
            res = opt.cim(Qubo(Q=Q), level=self.tier)
        finally:
            opt.close()

        x = [int(v) for v in np.asarray(res.values).ravel()]
        return SolveResult(
            x=x,
            energy=float(res.energy),
            backend=f"metis-cim-{self.tier}",
            elapsed_ms=(time.perf_counter() - t0) * 1000,
            n_vars=Q.shape[0],
            meta={
                "task_id": getattr(res, "task_id", ""),
                "effective_parameters": str(getattr(res, "effective_parameters", "")),
            },
        )

    def solve(self, q: QUBO) -> SolveResult:
        """求解一个 QUBO 对象（自动对称化 + 定点化）。"""
        Q = q.to_matrix()
        # 对称化
        Qs = np.round(Q + Q.T - np.diag(np.diag(Q))).astype(np.int64)
        # 压到 14 位内
        m = max(abs(Qs.min()), abs(Qs.max()), 1)
        if m > 8191:
            Qs = np.round(Qs * (8000.0 / m)).astype(np.int64)
        return self.solve_qubo(Qs)


# ---------------------------------------------------------------- 统一入口


def solve(
    q: QUBO,
    backend: str = "annealing",
    seed: Optional[int] = None,
    metis_key: Optional[str] = None,
    metis_tier: str = "fast",
) -> SolveResult:
    """求解一个 QUBO。

    backend: bruteforce | greedy | annealing | metis
    """
    t0 = time.perf_counter()
    if backend == "metis":
        return MetisClient(api_key=metis_key, tier=metis_tier).solve(q)

    x, e = _run_classic(q, backend, seed)
    return SolveResult(
        x=x,
        energy=e,
        backend=backend,
        elapsed_ms=(time.perf_counter() - t0) * 1000,
        n_vars=q.n,
    )


def compare_backends(
    q: QUBO,
    backends: Tuple[str, ...] = ("greedy", "annealing"),
    seed: Optional[int] = 0,
) -> List[SolveResult]:
    """跑多个后端做对比。量子解和经典基线对比是评审看重的点。"""
    out = []
    for b in backends:
        try:
            out.append(solve(q, backend=b, seed=seed))
        except Exception as e:
            print(f"[solver] {b} 失败: {type(e).__name__}: {e}")
    return out
