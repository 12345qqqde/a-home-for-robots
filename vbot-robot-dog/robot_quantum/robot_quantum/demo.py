"""量子混合算力在机械狗上的应用：路径规划与动作序列优化。

三个演示：
  1. 多点巡检路径规划（TSP）—— 量子 vs 经典基线
  2. 动作序列规划 —— 触摸交互的动作顺序
  3. 任务分配 —— 目标分给巡检批次

用法：
    python3 -m robot_quantum.demo                  # 全部演示
    python3 -m robot_quantum.demo --problem tsp    # 只跑路径规划
    python3 -m robot_quantum.demo --backend metis  # 用量子算力（需要 METIS_API_KEY）
    python3 -m robot_quantum.demo --points 6       # 6 个巡检点
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from typing import Dict, List, Optional

import numpy as np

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
    solve_tsp_exact,
    tsp_is_valid,
    tsp_length,
)
from .qubo import QUBO
from .solvers import MetisClient, compare_backends, solve


def _sep(title: str) -> None:
    print()
    print("=" * 72)
    print(title)
    print("=" * 72)


# ---------------------------------------------------------------- 1. TSP


def demo_tsp(n_points: int, backend: str, seed: Optional[int], metis_key: Optional[str]) -> Dict:
    _sep(f"1. 多点巡检路径规划（{n_points} 个点，QUBO 变量数 {n_points**2}）")

    # 巡检点：机械狗在场地里要依次访问的位置（米）
    rng = np.random.default_rng(seed)
    pts = rng.uniform(-3.0, 3.0, size=(n_points, 2))
    pts[0] = (0.0, 0.0)            # 0 号是充电桩/起点
    dist = distance_matrix(pts)

    q, m = build_tsp(dist)
    print(f"巡检点坐标: {[(round(float(x),2), round(float(y),2)) for x,y in pts]}")
    print(f"QUBO: {q.n} 个变量, 惩罚系数 A={m['penalty']:.1f}")
    print(f"Ising: {len(q.to_ising()[0])} 个 h 项, {len(q.to_ising()[1])} 个 J 项")
    print()

    results = {}

    # 经典基线 1：最近邻启发式
    nn = baseline_nearest_neighbor(dist)
    nn_len = tsp_length(nn, dist)
    results["nearest_neighbor"] = {"order": nn, "length": round(nn_len, 3)}
    print(f"[经典] 最近邻:  顺序 {nn}  路程 {nn_len:.3f}m")

    # 经典基线 2：精确最优（n 小的时候可枚举）
    exact_len = None
    if n_points <= 9:
        ex, exact_len = solve_tsp_exact(dist)
        results["exact"] = {"order": ex, "length": round(exact_len, 3)}
        print(f"[经典] 精确最优: 顺序 {ex}  路程 {exact_len:.3f}m  ← 基准")

    # QUBO 求解
    backends = ("greedy", "annealing") if backend != "metis" else ("metis",)
    for r in compare_backends(q, backends=backends + ("annealing",) if backend == "metis" else backends, seed=seed):
        order = decode_tsp(r.x, m)
        valid = tsp_is_valid(order, n_points)
        length = tsp_length(order, dist) if valid else math.inf
        results[r.backend] = {
            "order": order, "valid": valid, "length": round(length, 3) if math.isfinite(length) else None,
            "energy": round(r.energy, 4), "elapsed_ms": round(r.elapsed_ms, 1),
        }
        flag = "合法" if valid else "违规"
        print(f"[{r.backend:<9}] 顺序 {order}  {flag}  路程 {length:.3f}m  "
              f"能量 {r.energy:.3f}  {r.elapsed_ms:.0f}ms")

    # 量子解（凭证可用时）
    if MetisClient(api_key=metis_key).available:
        try:
            r = solve(q, backend="metis", metis_key=metis_key)
            order = decode_tsp(r.x, m)
            valid = tsp_is_valid(order, n_points)
            length = tsp_length(order, dist) if valid else math.inf
            results["metis"] = {
                "order": order, "valid": valid,
                "length": round(length, 3) if math.isfinite(length) else None,
                "energy": round(r.energy, 4), "elapsed_ms": round(r.elapsed_ms, 1),
            }
            print(f"[metis   ] 顺序 {order}  {'合法' if valid else '违规'}  "
                  f"路程 {length:.3f}m  能量 {r.energy:.3f}  {r.elapsed_ms:.0f}ms")
        except Exception as e:
            print(f"[metis   ] 不可用: {type(e).__name__}: {e}")
    else:
        print("[metis   ] 未配置 METIS_API_KEY，跳过量子求解")

    # 对比
    print()
    nn_l = results["nearest_neighbor"]["length"]
    for name in ("greedy", "annealing", "metis"):
        r = results.get(name)
        if not r or not r.get("length"):
            continue
        gap_nn = (nn_l - r["length"]) / nn_l * 100
        line = f"{name:<10} 比最近邻短 {gap_nn:+.1f}%"
        if exact_len:
            gap_ex = (r["length"] - exact_len) / exact_len * 100
            line += f"   距最优 {gap_ex:+.1f}%"
        print(line)
    if exact_len:
        print(f"{'精确最优':<10} 基准 {exact_len:.3f}m（量子求解器的目标）")

    return results


# ---------------------------------------------------------------- 2. 动作序列


def demo_actions(backend: str, seed: Optional[int], metis_key: Optional[str]) -> Dict:
    _sep("2. 触摸交互动作序列规划")

    # 候选动作：来自 robot_touch 的真实动作
    actions = [
        ActionSpec("nod",    0.8, 1.0, (0.0, 0.0),  value=2.0),
        ActionSpec("crouch", 1.6, 2.5, (0.0, -0.05), value=3.0),
        ActionSpec("wave",   1.2, 1.8, (0.05, 0.0), value=2.5),
        ActionSpec("wiggle", 1.0, 1.5, (-0.05, 0.0), value=2.0),
        ActionSpec("stand",  0.9, 1.2, (0.0, 0.0),  value=1.5),
    ]
    n = len(actions)
    # 动作间转移代价：姿态差异越大越贵
    trans = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            if i == j:
                trans[i, j] = 0.0
            else:
                pi, pj = actions[i].pose_after, actions[j].pose_after
                trans[i, j] = 1.0 + 10.0 * math.hypot(pi[0] - pj[0], pi[1] - pj[1])

    q, m = build_action_sequence(actions, trans, time_budget=6.0)
    print(f"候选动作: {[a.name for a in actions]}")
    print(f"时间预算: 6.0s，QUBO {q.n} 个变量")
    print()

    results = {}
    for r in compare_backends(q, backends=("greedy", "annealing"), seed=seed):
        seq = decode_action_sequence(r.x, m)
        dur = sum(a.duration for a in actions if a.name in seq)
        ene = sum(a.energy for a in actions if a.name in seq)
        results[r.backend] = {"sequence": seq, "duration": round(dur, 2),
                              "energy": round(ene, 2), "qubo_energy": round(r.energy, 3)}
        print(f"[{r.backend:<9}] 序列 {seq}  耗时 {dur:.1f}s  能耗 {ene:.1f}  "
              f"QUBO 能量 {r.energy:.3f}")

    if MetisClient(api_key=metis_key).available:
        try:
            r = solve(q, backend="metis", metis_key=metis_key)
            seq = decode_action_sequence(r.x, m)
            dur = sum(a.duration for a in actions if a.name in seq)
            results["metis"] = {"sequence": seq, "duration": round(dur, 2),
                                "qubo_energy": round(r.energy, 3)}
            print(f"[metis   ] 序列 {seq}  耗时 {dur:.1f}s  QUBO 能量 {r.energy:.3f}")
        except Exception as e:
            print(f"[metis   ] 不可用: {type(e).__name__}: {e}")
    else:
        print("[metis   ] 未配置 METIS_API_KEY，跳过")

    return results


# ---------------------------------------------------------------- 3. 任务分配


def demo_assignment(backend: str, seed: Optional[int], metis_key: Optional[str]) -> Dict:
    _sep("3. 多目标巡检批次分配")

    # 4 个检测目标分给 3 个巡检批次，成本 = 距离 + 耗时
    cost = [
        [2.1, 5.3, 8.0],
        [3.4, 1.9, 6.2],
        [7.5, 4.1, 2.3],
        [6.0, 2.8, 3.9],
    ]
    q, m = build_assignment(cost)
    print(f"成本矩阵: {cost}")
    print(f"QUBO {q.n} 个变量（{m['n']} 目标 × {m['m']} 批次）")
    print()

    results = {}
    for r in compare_backends(q, backends=("greedy", "annealing"), seed=seed):
        assign = decode_assignment(r.x, m)
        total = sum(cost[u][assign[u]] for u in range(m["n"]) if assign[u] >= 0)
        results[r.backend] = {"assignment": assign, "total_cost": round(total, 2),
                              "energy": round(r.energy, 3)}
        print(f"[{r.backend:<9}] 分配 {assign}  总成本 {total:.2f}  能量 {r.energy:.3f}")

    return results


# ---------------------------------------------------------------- 主程序


def main() -> int:
    ap = argparse.ArgumentParser(description="量子混合算力在机械狗上的应用")
    ap.add_argument("--problem", default="all", choices=["all", "tsp", "actions", "assignment"])
    ap.add_argument("--backend", default="annealing",
                    choices=["greedy", "annealing", "bruteforce", "metis"])
    ap.add_argument("--points", type=int, default=5, help="TSP 巡检点数（变量数 = points²）")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--json", default=None, help="结果写到这个文件")
    args = ap.parse_args()

    import os

    metis_key = os.environ.get("METIS_API_KEY")
    print("量子混合算力 · 机械狗组合优化")
    print(f"后端: {args.backend}   随机种子: {args.seed}")
    print(f"metis 凭证: {'已配置' if metis_key else '未配置（只用经典基线）'}")

    out: Dict = {}
    if args.problem in ("all", "tsp"):
        out["tsp"] = demo_tsp(args.points, args.backend, args.seed, metis_key)
    if args.problem in ("all", "actions"):
        out["actions"] = demo_actions(args.backend, args.seed, metis_key)
    if args.problem in ("all", "assignment"):
        out["assignment"] = demo_assignment(args.backend, args.seed, metis_key)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2, default=str)
        print(f"\n结果写入 {args.json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
