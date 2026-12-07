"""QUBO 建模：把机器人的组合优化问题转成 QUBO/Ising 矩阵。

为什么用 QUBO：
  * 量子退火器和量子-经典混合求解器只吃 QUBO/Ising
  * 机器人里的路径规划、任务分配、资源调度都能表达成 QUBO
  * 约束通过惩罚项并入目标函数

本模块只负责「建模 + 经典基线」，不调用任何量子设备。
拿到 metis 凭证后，`solve()` 里把经典求解器换成平台调用即可。

核心公式（数耀量生官方教程）：
    min F(x) = Σ a_i x_i + Σ_{i<j} b_ij x_i x_j
    约束用惩罚项并入：A·(Σ x_i − 1)²
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


@dataclass
class QUBO:
    """一个 QUBO 模型。

    变量编号 0..n-1，系数用字典存：
      linear[i]      -> a_i
      quadratic[i,j] -> b_ij（i<j）
    """

    n: int
    linear: Dict[int, float] = field(default_factory=dict)
    quadratic: Dict[Tuple[int, int], float] = field(default_factory=dict)
    offset: float = 0.0
    name: str = "qubo"

    # ------------------------------------------------------------------ 构建

    def add_linear(self, i: int, v: float) -> None:
        self.linear[i] = self.linear.get(i, 0.0) + v

    def add_quadratic(self, i: int, j: int, v: float) -> None:
        if i == j:
            self.add_linear(i, v)   # x_i² = x_i
            return
        a, b = (i, j) if i < j else (j, i)
        self.quadratic[(a, b)] = self.quadratic.get((a, b), 0.0) + v

    def add_offset(self, v: float) -> None:
        self.offset += v

    def merge(self, other: "QUBO", scale: float = 1.0) -> None:
        """并入另一个 QUBO（用于叠加惩罚项）。"""
        for i, v in other.linear.items():
            self.add_linear(i, v * scale)
        for (i, j), v in other.quadratic.items():
            self.add_quadratic(i, j, v * scale)
        self.offset += other.offset * scale

    # ------------------------------------------------------------------ 约束

    def add_equality(self, idx: Sequence[int], target: float, penalty: float) -> None:
        """加等式约束 penalty·(Σ x_i − target)²。

        展开：(Σx)² − 2·target·Σx + target²
             = Σx_i + 2Σ_{i<j}x_ix_j − 2·target·Σx_i + target²
        """
        for i in idx:
            self.add_linear(i, penalty * (1.0 - 2.0 * target))
        for a, b in itertools.combinations(idx, 2):
            self.add_quadratic(a, b, penalty * 2.0)
        self.add_offset(penalty * target * target)

    def add_exactly_one(self, idx: Sequence[int], penalty: float) -> None:
        """恰好选一个。"""
        self.add_equality(idx, 1.0, penalty)

    def add_at_most_one(self, idx: Sequence[int], penalty: float) -> None:
        """最多选一个：penalty·Σ_{i<j} x_i x_j。"""
        for a, b in itertools.combinations(idx, 2):
            self.add_quadratic(a, b, penalty)

    # ------------------------------------------------------------------ 求值

    def energy(self, x: Sequence[int]) -> float:
        """算一个解的能量。"""
        e = self.offset
        for i, v in self.linear.items():
            if x[i]:
                e += v
        for (i, j), v in self.quadratic.items():
            if x[i] and x[j]:
                e += v
        return e

    def to_matrix(self) -> np.ndarray:
        """转成上三角 Q 矩阵，f(x) = xᵀQx + offset。"""
        Q = np.zeros((self.n, self.n), dtype=np.float64)
        for i, v in self.linear.items():
            Q[i, i] += v
        for (i, j), v in self.quadratic.items():
            Q[i, j] += v
        return Q

    def to_ising(self) -> Tuple[Dict[int, float], Dict[Tuple[int, int], float], float]:
        """转 Ising：s_i = 2x_i − 1。

        x_i = (s_i + 1)/2 代入展开。
        """
        h: Dict[int, float] = {}
        J: Dict[Tuple[int, int], float] = {}
        const = self.offset

        for i, a in self.linear.items():
            h[i] = h.get(i, 0.0) + a / 2.0
            const += a / 2.0
        for (i, j), b in self.quadratic.items():
            J[(i, j)] = J.get((i, j), 0.0) + b / 4.0
            h[i] = h.get(i, 0.0) + b / 4.0
            h[j] = h.get(j, 0.0) + b / 4.0
            const += b / 4.0
        return h, J, const

    @property
    def n_vars(self) -> int:
        return self.n


# ---------------------------------------------------------------- 经典基线


def solve_bruteforce(q: QUBO) -> Tuple[List[int], float]:
    """穷举求解。变量少时用（n ≤ 20）。"""
    best_e = math.inf
    best_x: List[int] = []
    for bits in itertools.product((0, 1), repeat=q.n):
        e = q.energy(bits)
        if e < best_e:
            best_e, best_x = e, list(bits)
    return best_x, best_e


def solve_greedy(q: QUBO, restarts: int = 30, seed: Optional[int] = None) -> Tuple[List[int], float]:
    """贪心 + 局部搜索。

    不是最优解，但快，用作量子求解器的对照基线。
    """
    rng = np.random.default_rng(seed)
    best_e = math.inf
    best_x: List[int] = [0] * q.n

    for _ in range(restarts):
        x = [int(v) for v in rng.integers(0, 2, q.n)]
        e = q.energy(x)
        improved = True
        while improved:
            improved = False
            for i in range(q.n):
                x[i] ^= 1
                ne = q.energy(x)
                if ne < e - 1e-12:
                    e = ne
                    improved = True
                else:
                    x[i] ^= 1
        if e < best_e:
            best_e, best_x = e, x
    return best_x, best_e


def solve_simulated_annealing(
    q: QUBO, sweeps: int = 300, restarts: int = 8, seed: Optional[int] = None
) -> Tuple[List[int], float]:
    """模拟退火。经典启发式里质量较好的。

    能量增量用增量计算而不是全量重算：
    翻转一个变量的 ΔE 只涉及它的 linear 项和关联的 quadratic 项，
    复杂度 O(deg) 而不是 O(n)，sweeps 能开大很多。
    """
    rng = np.random.default_rng(seed)

    # 预建邻接表：翻转 i 会影响哪些 j
    adj: List[List[Tuple[int, float]]] = [[] for _ in range(q.n)]
    for (i, j), v in q.quadratic.items():
        adj[i].append((j, v))
        adj[j].append((i, v))
    lin = [q.linear.get(i, 0.0) for i in range(q.n)]

    def delta(x: List[int], i: int) -> float:
        """翻转 x[i] 带来的能量变化。"""
        # 线性项：x_i 从 0->1 加 lin，1->0 减 lin
        d = lin[i] if x[i] == 0 else -lin[i]
        # 二次项：Σ_j q_ij x_j，符号跟着 x_i 翻转
        s = 0.0
        for j, v in adj[i]:
            if x[j]:
                s += v
        d += s if x[i] == 0 else -s
        return d

    best_e = math.inf
    best_x: List[int] = [0] * q.n

    for _ in range(restarts):
        x = [int(v) for v in rng.integers(0, 2, q.n)]
        e = q.energy(x)
        for sweep in range(sweeps):
            temp = max(1e-6, 1.0 * (1.0 - sweep / sweeps))
            for i in range(q.n):
                d = delta(x, i)
                if d < 0 or rng.random() < math.exp(-d / temp):
                    x[i] ^= 1
                    e += d
            if e < best_e:
                best_e, best_x = e, list(x)
    return best_x, best_e
