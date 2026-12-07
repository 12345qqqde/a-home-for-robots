"""机器人组合优化问题 → QUBO。

三个直接能用在机械狗上的问题：
  1. 多点巡检路径规划（TSP）—— 访问顺序最优
  2. 多目标分配（Assignment）—— 哪个目标交给哪次巡检
  3. 动作序列规划 —— 触摸交互的动作顺序与能耗最优

编码方式按数耀量生官方教程：「地点 × 位置」编码。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .qubo import QUBO


# ================================================================ 1. 路径规划


def build_tsp(
    dist: Sequence[Sequence[float]],
    penalty: Optional[float] = None,
    forbidden: Optional[Sequence[Tuple[int, int]]] = None,
) -> Tuple[QUBO, Dict]:
    """多点巡检路径规划（TSP）。

    变量 x[u][j] = 1 表示地点 u 在第 j 个位置被访问。
    共 N² 个变量。

    min H = D + A·P
      D = 总距离（含回程）
      P = 每行每列的元素和偏离 1 的平方之和

    Args:
        dist: N×N 距离矩阵
        penalty: 惩罚系数 A。None 时自动按最大距离的 2 倍取
        forbidden: 不可通行的边 [(u,v), ...]

    Returns:
        (QUBO, 变量映射)
    """
    n = len(dist)
    d = np.asarray(dist, dtype=np.float64)

    def var(u: int, j: int) -> int:
        return u * n + j

    q = QUBO(n=n * n, name=f"tsp{n}")

    # ---- 惩罚系数：必须大于任何合法路线的距离差 ----
    # 官方教程：A=20 对应距离最大 6 的例子，A 取最大距离的 2 倍以上
    if penalty is None:
        finite = d[np.isfinite(d)]
        penalty = float(finite.max() * 2.0) if finite.size else 10.0

    # ---- 约束 P：每行每列恰好一个 1 ----
    for u in range(n):                       # 每个地点只去一次
        q.add_exactly_one([var(u, j) for j in range(n)], penalty)
    for j in range(n):                       # 每个位置只有一个地点
        q.add_exactly_one([var(u, j) for u in range(n)], penalty)

    # ---- 距离 D：相邻位置之间的转移成本 ----
    for j in range(n):
        jn = (j + 1) % n                     # 最后一个位置回到第一个
        for u in range(n):
            for v in range(n):
                if u == v:
                    continue
                q.add_quadratic(var(u, j), var(v, jn), float(d[u, v]))

    # ---- 禁行边：加大惩罚，而不是把距离设 0 ----
    # 官方教程明确：不可通行的边要加禁行惩罚，不能只把距离设 0
    if forbidden:
        for u, v in forbidden:
            for j in range(n):
                jn = (j + 1) % n
                q.add_quadratic(var(u, j), var(v, jn), penalty * 2.0)

    mapping = {
        "kind": "tsp",
        "n": n,
        "var": var,
        "penalty": penalty,
        "dist": d,
    }
    return q, mapping


def decode_tsp(x: Sequence[int], mapping: Dict) -> List[int]:
    """把 QUBO 解还原成访问顺序。"""
    n = mapping["n"]
    var = mapping["var"]
    order = [-1] * n
    for u in range(n):
        for j in range(n):
            if x[var(u, j)]:
                order[j] = u
                break
    return order


def tsp_is_valid(order: Sequence[int], n: int) -> bool:
    """检查解是否合法（每个地点恰好一次）。"""
    return len(order) == n and set(order) == set(range(n)) and -1 not in order


def tsp_length(order: Sequence[int], dist: np.ndarray) -> float:
    """算路线总长（含回程）。"""
    if not tsp_is_valid(order, len(dist)):
        return math.inf
    total = 0.0
    for j in range(len(order)):
        u, v = order[j], order[(j + 1) % len(order)]
        total += float(dist[u, v])
    return total


# ================================================================ 2. 任务分配


def build_assignment(
    cost: Sequence[Sequence[float]],
    penalty: Optional[float] = None,
) -> Tuple[QUBO, Dict]:
    """多目标分配：把 N 个目标分给 M 个执行单元，总成本最低。

    变量 x[u][k] = 1 表示目标 u 交给执行单元 k。

    Args:
        cost: N×M 成本矩阵
    """
    n, m = len(cost), len(cost[0])
    c = np.asarray(cost, dtype=np.float64)

    def var(u: int, k: int) -> int:
        return u * m + k

    q = QUBO(n=n * m, name=f"assign{n}x{m}")

    if penalty is None:
        finite = c[np.isfinite(c)]
        penalty = float(finite.max() * 2.0) if finite.size else 10.0

    # 每个目标恰好分给一个单元
    for u in range(n):
        q.add_exactly_one([var(u, k) for k in range(m)], penalty)

    # 成本项
    for u in range(n):
        for k in range(m):
            q.add_linear(var(u, k), float(c[u, k]))

    return q, {"kind": "assignment", "n": n, "m": m, "var": var, "penalty": penalty, "cost": c}


def decode_assignment(x: Sequence[int], mapping: Dict) -> List[int]:
    """还原成「每个目标分给哪个单元」。"""
    n, m, var = mapping["n"], mapping["m"], mapping["var"]
    out = [-1] * n
    for u in range(n):
        for k in range(m):
            if x[var(u, k)]:
                out[u] = k
                break
    return out


# ================================================================ 3. 动作序列规划


@dataclass
class ActionSpec:
    """一个可执行动作。"""

    name: str
    duration: float              # 执行耗时（秒）
    energy: float                # 能耗代价
    pose_after: Tuple[float, float] = (0.0, 0.0)   # 执行后的位姿偏移（米）
    value: float = 1.0           # 动作的价值。不执行的代价 = value，避免全 0 最优


def build_action_sequence(
    actions: Sequence[ActionSpec],
    transitions: Sequence[Sequence[float]],
    penalty: Optional[float] = None,
    time_budget: Optional[float] = None,
) -> Tuple[QUBO, Dict]:
    """动作序列规划：选一个动作子集并排好顺序，使总代价最低。

    变量 x[a][j] = 1 表示动作 a 排在第 j 位。

    与 TSP 的区别：
      * 允许「不执行」某些动作（用 slack 变量）
      * 可以加时间预算约束

    Args:
        actions: 候选动作
        transitions: 动作间转移代价矩阵（A×A）
        time_budget: 总时间上限（秒），None 表示不限
    """
    a_n = len(actions)
    slots = a_n                          # 最多排满所有动作
    t = np.asarray(transitions, dtype=np.float64)

    def var(a: int, j: int) -> int:
        return a * slots + j

    # 额外变量：每个动作「是否被执行」
    exec_base = a_n * slots

    def exec_var(a: int) -> int:
        return exec_base + a

    q = QUBO(n=a_n * slots + a_n, name=f"actseq{a_n}")

    if penalty is None:
        finite = t[np.isfinite(t)]
        base = float(finite.max() if finite.size else 1.0)
        penalty = base * 2.0 + max(act.energy for act in actions) * 2.0

    # ---- 约束 1：每个位置最多一个动作 ----
    for j in range(slots):
        q.add_at_most_one([var(a, j) for a in range(a_n)], penalty)

    # ---- 约束 2：动作要么排在某个位置，要么不执行 ----
    # skip_a = 1 表示动作 a 不执行。
    # Σ_j x[a][j] + skip_a = 1  →  排了位置就不能 skip，skip 了就不能排位置
    for a in range(a_n):
        q.add_equality([var(a, j) for j in range(slots)] + [exec_var(a)], 1.0, penalty)

    # ---- 目标：能耗 + 转移代价 ----
    for a in range(a_n):
        for j in range(slots):
            q.add_linear(var(a, j), actions[a].energy)

    for j in range(slots):
        jn = (j + 1) % slots
        for a in range(a_n):
            for b in range(a_n):
                if a == b:
                    continue
                q.add_quadratic(var(a, j), var(b, jn), float(t[a, b]))

    # ---- 不执行的动作要付出代价 = 它的价值 ----
    # skip_a 是「不执行」标记，所以这里加正的 value：
    # 跳过就损失这份价值，求解器为了省代价会倾向执行。
    for a in range(a_n):
        q.add_linear(exec_var(a), actions[a].value)

    # ---- 时间预算约束 ----
    if time_budget is not None:
        # 超预算的动作强制放弃：加一个大于 value 的代价
        for a in range(a_n):
            if actions[a].duration > time_budget:
                q.add_linear(exec_var(a), penalty)

    mapping = {
        "kind": "action_sequence",
        "n_actions": a_n,
        "slots": slots,
        "var": var,
        "exec_var": exec_var,
        "actions": actions,
        "transitions": t,
        "penalty": penalty,
    }
    return q, mapping


def decode_action_sequence(x: Sequence[int], mapping: Dict) -> List[str]:
    """还原成动作名序列。"""
    a_n, slots, var = mapping["n_actions"], mapping["slots"], mapping["var"]
    names: List[str] = []
    for j in range(slots):
        for a in range(a_n):
            if x[var(a, j)]:
                names.append(mapping["actions"][a].name)
                break
    return names


# ================================================================ 工具


def distance_matrix(points: Sequence[Tuple[float, float]]) -> np.ndarray:
    """欧氏距离矩阵。"""
    p = np.asarray(points, dtype=np.float64)
    diff = p[:, None, :] - p[None, :, :]
    return np.sqrt((diff ** 2).sum(axis=-1))


def baseline_nearest_neighbor(dist: np.ndarray, start: int = 0) -> List[int]:
    """最近邻启发式（经典基线，用来和量子解对比）。"""
    n = len(dist)
    unvisited = set(range(n)) - {start}
    order = [start]
    while unvisited:
        cur = order[-1]
        nxt = min(unvisited, key=lambda v: dist[cur, v])
        order.append(nxt)
        unvisited.discard(nxt)
    return order


def solve_tsp_exact(dist: np.ndarray, start: int = 0) -> Tuple[List[int], float]:
    """精确最优（排列枚举）。

    用作基准：量子解和启发式解都应该和它比。
    复杂度 O((n-1)!)，n ≤ 9 时可用。
    """
    import itertools

    n = len(dist)
    others = [i for i in range(n) if i != start]
    best_order: List[int] = []
    best_len = float("inf")
    for perm in itertools.permutations(others):
        order = [start] + list(perm)
        length = tsp_length(order, dist)
        if length < best_len:
            best_len, best_order = length, order
    return best_order, best_len
