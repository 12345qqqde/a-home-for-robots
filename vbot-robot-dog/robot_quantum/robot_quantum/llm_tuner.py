"""LLM 辅助调参：让 LLM 分析演示轨迹，推荐量子增广参数。

为什么需要 LLM：
  增广参数（chunk_size、smooth_weight、n_new）依赖轨迹特性，
  手调要试很多次。LLM 能根据轨迹统计特征给出合理初值，
  再用经典退火本地验证（不耗量子额度），确认后才提交量子。

流程：
  轨迹统计 → LLM 推荐参数 → 经典退火验证 → 提交量子采样

用法：
    from robot_quantum.llm_tuner import recommend_params, validate_params
    cfg = recommend_params(trajs, llm=LLMClient())
    ok, metrics = validate_params(trajs, cfg)
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .quantum_augment import AugmentConfig, QuantumAugmenter, Trajectory


def trajectory_stats(trajs: Sequence[Trajectory]) -> Dict[str, Any]:
    """统计轨迹特征，给 LLM 做输入。"""
    all_act = np.concatenate([t.actions for t in trajs], axis=0)
    diffs = np.concatenate([np.diff(t.actions, axis=0) for t in trajs], axis=0)
    return {
        "n_trajectories": len(trajs),
        "frames": [len(t) for t in trajs],
        "total_frames": int(sum(len(t) for t in trajs)),
        "act_dim": int(all_act.shape[-1]),
        "obs_dim": int(trajs[0].obs_dim) if trajs else 0,
        "act_min": np.round(all_act.min(axis=0), 4).tolist(),
        "act_max": np.round(all_act.max(axis=0), 4).tolist(),
        "act_mean": np.round(all_act.mean(axis=0), 4).tolist(),
        "act_std": np.round(all_act.std(axis=0), 4).tolist(),
        "mean_step_change": round(float(np.abs(diffs).mean()), 5),
        "max_step_change": round(float(np.abs(diffs).max()), 5),
        "has_images": bool(trajs and trajs[0].images is not None),
    }


PROMPT = """你是机器人模仿学习与量子优化专家。

我有 {n_trajectories} 条机械狗演示轨迹，统计特征：
- 总帧数 {total_frames}，动作维度 {act_dim}，观测维度 {obs_dim}
- 动作范围: {act_min} ~ {act_max}
- 动作标准差: {act_std}
- 相邻帧平均变化 {mean_step_change}，最大 {max_step_change}

我要用量子采样（CIM 相干光量子计算机）做动作轨迹增广。QUBO 编码参数：
- n_bits: 每维量化比特数。硬件限制 14 位，只有 4 可行（6/8 会超界）
- chunk_size: 动作 chunk 长度，范围 2-12
- smooth_weight: 平滑性权重 0-1，越大越平滑
- n_new: 生成多少条新轨迹

约束：变量数 = chunk_size × act_dim × n_bits，压缩后行和要在 [-8191, 8192]。

请推荐参数。只回复 JSON，不要其他文字：
{{"chunk_size": N, "smooth_weight": x, "n_new": M, "reason": "一句话理由"}}"""


def recommend_params(
    trajs: Sequence[Trajectory],
    llm=None,
    model: str = "gpt-6.2-sol",
) -> Tuple[AugmentConfig, Dict]:
    """让 LLM 推荐增广参数。

    LLM 不可用时返回经验默认值。
    """
    stats = trajectory_stats(trajs)
    default = AugmentConfig(n_bits=4, chunk_size=8, smooth_weight=0.5, n_new=20)

    if llm is None or not llm.available:
        return default, {"source": "default", "stats": stats}

    prompt = PROMPT.format(**stats)
    try:
        r = llm.chat(prompt, model=model, max_tokens=400, temperature=0.3)
        m = re.search(r"\{[^{}]*\}", r.content, re.S)
        if not m:
            return default, {"source": "default", "error": "LLM 没返回 JSON",
                             "raw": r.content[:300], "stats": stats}
        d = json.loads(m.group(0))
        cfg = AugmentConfig(
            n_bits=4,                                   # 硬件限制，固定 4
            chunk_size=int(d.get("chunk_size", 8)),
            smooth_weight=float(d.get("smooth_weight", 0.5)),
            n_new=int(d.get("n_new", 20)),
        )
        # 兜底范围
        cfg.chunk_size = max(2, min(12, cfg.chunk_size))
        cfg.smooth_weight = max(0.0, min(1.0, cfg.smooth_weight))
        cfg.n_new = max(1, min(200, cfg.n_new))
        return cfg, {"source": "llm", "model": r.model,
                     "reason": d.get("reason", ""), "stats": stats,
                     "elapsed_s": round(r.elapsed_s, 2)}
    except Exception as e:
        return default, {"source": "default", "error": f"{type(e).__name__}: {e}",
                         "stats": stats}


def validate_params(
    trajs: Sequence[Trajectory],
    cfg: AugmentConfig,
    n_trials: int = 3,
) -> Tuple[bool, Dict]:
    """用经典退火本地验证参数（不消耗量子额度）。

    检查两件事：
      1. QUBO 满足 CIM 14 位约束
      2. 增广轨迹贴合原演示且平滑

    Returns:
        (是否通过, 指标)
    """
    from .metis_backend import check_cim_limits
    from .qubo import QUBO, solve_simulated_annealing

    aug = QuantumAugmenter(api_key="dummy")
    metrics: Dict[str, Any] = {"trials": [], "cim_ok": False}

    for k in range(n_trials):
        src = trajs[k % len(trajs)]
        if len(src) < cfg.chunk_size + 1:
            continue
        start = int(np.random.randint(0, len(src) - cfg.chunk_size))
        target = src.actions[start:start + cfg.chunk_size]

        Q, info = aug.build_chunk_qubo(target, None, cfg)
        Q2, i2 = aug._fit_scale(Q, info)
        lo, hi, ok = check_cim_limits(Q2)
        metrics["cim_ok"] = metrics["cim_ok"] or ok
        metrics.setdefault("range", (lo, hi))
        metrics.setdefault("n_vars", info["n_vars"])

        # 经典退火求解
        q = QUBO(n=Q2.shape[0])
        Qf = Q2.astype(float)
        for i in range(Q2.shape[0]):
            if Qf[i, i]:
                q.add_linear(i, float(Qf[i, i]))
            for j in range(i + 1, Q2.shape[0]):
                if Qf[i, j]:
                    q.add_quadratic(i, j, float(Qf[i, j]))
        x, _ = solve_simulated_annealing(q, sweeps=150, restarts=2, seed=k)
        dec = aug.decode_chunk(x, info)

        dev = float(np.abs(target - dec).mean())
        sm_o = float(np.abs(np.diff(target, axis=0)).mean())
        sm_a = float(np.abs(np.diff(dec, axis=0)).mean())
        metrics["trials"].append({
            "deviation": round(dev, 5),
            "smooth_orig": round(sm_o, 5),
            "smooth_aug": round(sm_a, 5),
        })

    if not metrics["trials"]:
        return False, {**metrics, "error": "轨迹太短"}

    avg_dev = float(np.mean([t["deviation"] for t in metrics["trials"]]))
    avg_sm_o = float(np.mean([t["smooth_orig"] for t in metrics["trials"]]))
    avg_sm_a = float(np.mean([t["smooth_aug"] for t in metrics["trials"]]))
    metrics.update({
        "avg_deviation": round(avg_dev, 5),
        "avg_smooth_orig": round(avg_sm_o, 5),
        "avg_smooth_aug": round(avg_sm_a, 5),
    })

    # 通过标准：满足硬件约束 + 偏差小 + 不比原轨迹粗糙
    passed = bool(
        metrics["cim_ok"]
        and avg_dev < 0.05
        and avg_sm_a <= avg_sm_o * 1.3
    )
    metrics["passed"] = passed
    return passed, metrics
