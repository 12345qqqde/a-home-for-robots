# -*- coding: utf-8 -*-
"""把 Metis 量子算力的剩余额度全部用掉。

计费口径（实测，非猜测）：
  · fast : cost == sample_number，默认 10 → 每次扣 10
  · ultra: cost == 1 → 每次扣 1
  · sample_number > 10 会让执行器报 INVALID_EXECUTOR_RESULT，但**照样扣满**，
    所以要走 sn=10 的正规路径，别拿报错换消耗。
限速：cim_qpm = 5 → 两次调用之间至少 13s。

每一轮用不同的巡检点集（真实点位 + 小幅扰动），这样花掉的额度同时产出
"哪些布局下量子解优于最近邻"的真实记录，而不是一堆重复的空转。
结果逐条落 JSONL，便于事后统计。

用法：python scripts/qtm_burn.py [--max-rounds N]
"""
import argparse
import json
import os
import sys
import time

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "robot_quantum"))
sys.path.insert(0, ROOT)

from metis_sdk import Optimizer, Qubo
from robot_quantum.metis_backend import build_tsp_cim, decode_tsp_cim

KEY = os.environ.get("METIS_API_KEY") or ""
SLUG = "team_fade27a1-ea69-4987-a352-a28f24b15dc3"
BASE = "https://metis.quantsparkle.cn"
OUT = os.path.join(ROOT, "percept", "qtm_burn.jsonl")
GAP = 5.0             # cim_qpm=5；单次求解本身约 13s，故循环约 18s ≈ 3.3 次/分，留足余量
FAST_SN = 10          # 实测唯一稳定的采样数；>10 必失败但仍扣费
ULTRA_SN = 1

# 真实巡检点位（viz_data.json），作为每轮扰动基准
REAL = np.array([[0.0, 0.0], [1.65, -1.65], [-1.2, 2.24],
                 [-2.97, 1.93], [1.78, -0.19], [-1.18, -1.33]])


def log(msg):
    print(time.strftime("[%H:%M:%S] ") + msg, flush=True)


def quota():
    import urllib.request
    req = urllib.request.Request(BASE + "/v0/teams/%s/quota" % SLUG,
                                 headers={"Authorization": "Bearer " + KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        q = json.loads(r.read().decode())
    c = q.get("quotas", {}).get("cim", {})
    out = {}
    for k in ("fast", "ultra"):
        d = c.get(k) or {}
        out[k] = {"available": d.get("available"), "consumed": d.get("consumed")}
    return out


def nn_len(D):
    """闭环路径长度（与 quantum_api.route_len 同口径：含最后一段回到起点）。"""
    n = len(D)
    seen = [0]
    cur = 0
    while len(seen) < n:
        nxt = min((j for j in range(n) if j not in seen), key=lambda j: D[cur][j])
        seen.append(nxt)
        cur = nxt
    return float(sum(D[seen[i]][seen[(i + 1) % n]] for i in range(n)))


def exact_len(D):
    """闭环穷举最优（同上口径）。n>9 不再穷举。"""
    import itertools
    n = len(D)
    if n > 9:
        return None, None
    best, bo = None, None
    for perm in itertools.permutations(range(1, n)):
        order = (0,) + perm
        L = sum(D[order[i]][order[(i + 1) % n]] for i in range(n))
        if best is None or L < best:
            best, bo = L, order
    return best, bo


def make_points(round_no):
    """每轮换一组点：真实点位 + 幅度随轮次变化的扰动，保持 n=6。"""
    rng = np.random.default_rng(1000 + round_no)
    jitter = 0.15 + 0.05 * (round_no % 6)
    p = REAL + rng.normal(0, jitter, REAL.shape)
    return np.round(p, 3)


def run_once(tier, points, round_no):
    n = len(points)
    D = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=2)
    Q, s, pen, info = build_tsp_cim(np.asarray(D, dtype=np.float64), None)
    if not info.get("ok"):
        return {"ok": False, "err": "Q 超出 14 位约束", "tier": tier, "round": round_no}

    sn = FAST_SN if tier == "fast" else None    # ultra 走已验证的默认参数（实测每次扣 1）
    t0 = time.time()
    opt = Optimizer(api_key=KEY)
    try:
        kw = {} if sn is None else {"sample_number": sn}
        res = opt.cim(Qubo(Q=Q), level=tier, **kw)
    finally:
        opt.close()
    elapsed = round(time.time() - t0, 2)

    cands = list(res.candidates or [])
    best, valid = None, 0
    for c in cands:
        x = [int(v) for v in np.asarray(c.values).ravel()]
        o = decode_tsp_cim(x, n)
        if o is None:
            continue
        valid += 1
        L = float(sum(D[o[i]][o[(i + 1) % n]] for i in range(n)))   # 闭环，口径同 nn_len
        if best is None or L < best[1]:
            best = (list(o), L, float(c.energy))

    nnl = nn_len(D)
    exl, exo = exact_len(D)
    rec = {
        "ok": True, "tier": tier, "round": round_no,
        "task_id": (getattr(res, "task_id", "") or "")[:12],
        "n": n, "n_vars": int(Q.shape[0]), "scale": s, "resolution_mm": info.get("resolution_mm"),
        "samples": len(cands), "valid_samples": valid,
        "elapsed_s": elapsed,
        "nn_length": round(nnl, 4),
        "exact_length": round(exl, 4) if exl else None,
        "quantum_length": round(best[1], 4) if best else None,
        "quantum_order": best[0] if best else None,
        "gap_vs_nn_pct": round((nnl - best[1]) / nnl * 100, 2) if best else None,
        "hit_optimal": bool(best and exl and abs(best[1] - exl) < 1e-6),
        "points": points.tolist(),
    }
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-rounds", type=int, default=999)
    a = ap.parse_args()

    if not KEY:
        raise SystemExit("METIS_API_KEY 未设置")

    log("额度（开始）：" + json.dumps(quota(), ensure_ascii=False))
    f = open(OUT, "a", encoding="utf-8")
    rounds = 0
    totals = {"fast": 0, "ultra": 0, "spent": 0, "ok": 0, "fail": 0, "optimal": 0}

    while rounds < a.max_rounds:
        q = quota()
        fa = (q["fast"] or {}).get("available") or 0
        ua = (q["ultra"] or {}).get("available") or 0
        if fa >= FAST_SN:
            tier = "fast"
        elif ua >= ULTRA_SN:
            tier = "ultra"
        else:
            log("额度已清空：fast=%s ultra=%s" % (fa, ua))
            break

        rounds += 1
        pts = make_points(rounds)
        try:
            rec = run_once(tier, pts, rounds)
        except Exception as e:  # noqa: BLE001
            rec = {"ok": False, "err": str(e)[:200], "tier": tier, "round": rounds}
        rec["quota_before"] = {"fast": fa, "ultra": ua}
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        f.flush()

        if rec.get("ok"):
            totals["ok"] += 1
            if rec.get("hit_optimal"):
                totals["optimal"] += 1
            log("#%d %s 合法 %d/%d 量子=%sm NN=%sm 最优=%s 命中最优=%s %.1fs"
                % (rounds, tier, rec["valid_samples"], rec["samples"],
                   rec["quantum_length"], rec["nn_length"],
                   rec["exact_length"], rec["hit_optimal"], rec["elapsed_s"]))
            if rec.get("quantum_length") and rec.get("exact_length") \
                    and rec["quantum_length"] < rec["exact_length"] - 1e-6:
                log("  !! 量子解优于本地穷举最优，理论异常，需复核")
        else:
            totals["fail"] += 1
            log("#%d %s 失败 %s" % (rounds, tier, rec.get("err", "")[:110]))

        time.sleep(GAP)

    f.close()
    final = quota()
    log("额度（结束）：" + json.dumps(final, ensure_ascii=False))
    log("统计：" + json.dumps(totals, ensure_ascii=False))
    log("明细：%s" % OUT)


if __name__ == "__main__":
    main()
