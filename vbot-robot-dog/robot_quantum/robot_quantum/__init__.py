"""量子混合算力在机器人上的应用：QUBO 建模 + 求解器后端。

问题：路径规划（TSP）、动作序列规划、任务分配。
后端：经典（bruteforce / greedy / annealing）+ metis 量子混合平台。
"""
from .problems import (
    ActionSpec,
    baseline_nearest_neighbor,
    build_action_sequence,
    build_assignment,
    build_tsp,
    decode_action_sequence,
    decode_assignment,
    decode_tsp,
    distance_matrix,
    tsp_is_valid,
    tsp_length,
)
from .qubo import QUBO, solve_bruteforce, solve_greedy, solve_simulated_annealing
from .solvers import MetisClient, SolveResult, compare_backends, solve

__all__ = [
    "QUBO", "solve_bruteforce", "solve_greedy", "solve_simulated_annealing",
    "build_tsp", "build_assignment", "build_action_sequence", "ActionSpec",
    "decode_tsp", "decode_assignment", "decode_action_sequence",
    "tsp_is_valid", "tsp_length", "distance_matrix", "baseline_nearest_neighbor",
    "solve", "compare_backends", "SolveResult", "MetisClient",
]
