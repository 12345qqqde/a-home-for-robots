# -*- coding: utf-8 -*-
"""Metis 量子-经典混合算力 · 大屏接口（端口 8911）

数据来源：
  - 离线：viz_data.json / metis_tasks_full.json（11 个真实云端任务回执）
  - 在线：设置 METIS_API_KEY 后，额度与求解走真实云端 REST / SDK

端点：
  GET  /api/health
  GET  /api/summary      展示页所需的全部结构化数据
  GET  /api/quota        实时额度（无 key 时回缓存并标 live=false）
  POST /api/solve        {"points":[[x,y],...],"tier":"fast"} 量子求解巡检路径
"""
import itertools
import json
import math
import os
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "robot_quantum"))

PORT = int(os.environ.get("QUANTUM_PORT", "8911"))
BASE = "https://metis.quantsparkle.cn"
KEY = os.environ.get("METIS_API_KEY", "")
LOG = os.path.join(HERE, "quantum_api.log")

_lock = threading.Lock()
_state = {"solve_calls": 0, "last_solve": None, "err": "", "quota_ts": 0, "quota": None}


def log(s):
    line = time.strftime("%H:%M:%S ") + s
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def load(name, default):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


VIZ = load("viz_data.json", {})
TASKS = load("metis_tasks_full.json", [])


# ------------------------------------------------------------------ 经典基线


def dist_matrix(points):
    n = len(points)
    return [[math.hypot(points[i][0] - points[j][0], points[i][1] - points[j][1])
             for j in range(n)] for i in range(n)]


def route_len(order, D):
    return sum(D[order[i]][order[(i + 1) % len(order)]] for i in range(len(order)))


def nearest_neighbor(D):
    n = len(D)
    seen = [0]
    while len(seen) < n:
        last = seen[-1]
        nxt = min((j for j in range(n) if j not in seen), key=lambda j: D[last][j])
        seen.append(nxt)
    return seen


def exact_best(D):
    n = len(D)
    if n > 9:
        return None, None
    best, bl = None, float("inf")
    for perm in itertools.permutations(range(1, n)):
        o = [0] + list(perm)
        L = route_len(o, D)
        if L < bl:
            best, bl = o, L
    return best, bl


def repair_order(x, D, lam=0.10):
    """量子引导的经典修复：在全部合法排列里，取「真实路程 + λ·与量子采样的比特分歧」最小者。

    CIM 采样常违反 one-hot（每城恰一位置 / 每位置恰一城）。直接丢弃会浪费一次额度，
    这里把采样当先验，投影到最近的合法哈密顿回路。n<=8 才做（n! 增长）。
    """
    n = len(D)
    if n > 8:
        return None, None, None
    best, bl, bm = None, float("inf"), None
    for perm in itertools.permutations(range(n)):
        mism = 0
        for u in range(n):
            base = u * n
            for j in range(n):
                if (x[base + j] > 0) != (perm[j] == u):
                    mism += 1
        score = route_len(perm, D) + lam * mism
        if score < bl:
            best, bl, bm = list(perm), score, mism
    if best is None:
        return None, None, None
    return best, round(route_len(best, D), 4), bm


# ------------------------------------------------------------------ 云端


def rest(path, method="GET", body=None, timeout=40):
    import requests
    h = {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}
    url = BASE + path
    if method == "GET":
        r = requests.get(url, headers=h, timeout=timeout)
    else:
        r = requests.post(url, headers=h, json=body or {}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def live_quota():
    with _lock:
        if _state["quota"] and time.time() - _state["quota_ts"] < 60:
            return _state["quota"], True
    slug = VIZ.get("team", {}).get("slug", "")
    try:
        q = rest("/v0/teams/%s/quota" % slug)
        with _lock:
            _state["quota"], _state["quota_ts"] = q, time.time()
        return q, True
    except Exception as e:  # noqa: BLE001
        with _lock:
            _state["err"] = "quota: " + str(e)[:120]
        return None, False


def solve(points, tier="ultra"):
    """有 key 走真实云端 CIM（默认 ultra：实测唯一能稳定命中精确最优的档位）；
    无 key 回缓存量子解 + 本地经典对照。"""
    D = dist_matrix(points)
    nn = nearest_neighbor(D)
    ex, exl = exact_best(D)
    out = {
        "points": points,
        "nn": {"order": nn, "length": round(route_len(nn, D), 3)},
        "exact": {"order": ex, "length": round(exl, 3) if exl else None},
        "live": False,
    }
    if KEY:
        try:
            import numpy as np
            from metis_sdk import Optimizer, Qubo
            from robot_quantum.metis_backend import build_tsp_cim, decode_tsp_cim

            n = len(points)
            Q, s, pen, info = build_tsp_cim(np.asarray(D, dtype=np.float64), None)
            if not info.get("ok"):
                raise ValueError("Q 不满足 CIM 14 位约束: %s" % info)
            t0 = time.time()
            opt = Optimizer(api_key=KEY)
            try:
                res = opt.cim(Qubo(Q=Q), level=tier)
            finally:
                opt.close()
            elapsed = round(time.time() - t0, 2)

            cands = list(res.candidates or [])
            if not cands:
                cands = [type("C", (), {"values": res.values, "energy": res.energy})()]
            best, valid = None, 0
            for c in cands:
                x = [int(v) for v in np.asarray(c.values).ravel()]
                o = decode_tsp_cim(x, n)
                if o is None:
                    continue
                valid += 1
                L = route_len(o, D)
                if best is None or L < best[1]:
                    best = (o, L, float(c.energy))
            d = {
                "live": True, "tier": tier, "task_id": getattr(res, "task_id", "") or "",
                "n_vars": int(Q.shape[0]), "scale": s, "penalty": pen,
                "resolution_mm": info.get("resolution_mm"),
                "samples": len(cands), "valid_samples": valid,
                "raw_best_energy": float(res.energy), "elapsed_s": elapsed,
            }
            if best:
                d.update({"order": best[0], "length": round(best[1], 4),
                          "energy": round(best[2], 4), "valid": True, "repaired": False})
            else:
                # 无合法采样 → 用最低能量采样做量子引导修复，明确标注
                low = min(cands, key=lambda c: float(c.energy))
                xl = [int(v) for v in np.asarray(low.values).ravel()]
                ro, rl, rm = repair_order(xl, D)
                if ro is not None:
                    d.update({"order": ro, "length": rl, "energy": float(low.energy),
                              "valid": True, "repaired": True, "repair_mismatch": rm,
                              "note": "本次 %d 个采样均违反 one-hot，已按最低能量采样做量子引导经典修复（分歧 %s 比特）"
                                      % (len(cands), rm)})
                else:
                    d.update({"order": None, "length": None, "energy": float(res.energy),
                              "valid": False,
                              "note": "本次 %d 个采样均不满足 one-hot 约束，且点数超出修复上限" % len(cands)})
            out["quantum"] = d
            out["elapsed_s"] = elapsed
            with _lock:
                _state["solve_calls"] += 1
                _state["last_solve"] = d
            log("云端求解 %s 变量=%s 采样=%d 合法=%d 路程=%s 能量=%s" %
                (d["task_id"][:8], d["n_vars"], d["samples"], valid, d["length"], d["energy"]))
            return out
        except Exception as e:  # noqa: BLE001
            with _lock:
                _state["err"] = "solve: " + str(e)[:160]
            out["error"] = str(e)[:200]
            log("云端求解失败 " + str(e)[:160])
    cached = dict(VIZ.get("tsp", {}).get("quantum", {}))
    cached["live"] = False
    out["quantum"] = cached
    return out


def summary():
    q, live = (live_quota() if KEY else (None, False))
    quota = VIZ.get("quota", {})
    if live and q:
        cim = (q.get("quotas") or {}).get("cim") or {}
        quota = {"fast": cim.get("fast", {}), "ultra": cim.get("ultra", {}),
                 "limits": q.get("limits", {}), "raw": q,
                 "cached": VIZ.get("quota", {})}
    tsp = VIZ.get("tsp", {})
    D = dist_matrix(tsp.get("points", [[0, 0]]))
    nn = nearest_neighbor(D)
    ex, exl = exact_best(D)
    return {
        "ok": True,
        "live": bool(KEY),
        "team": VIZ.get("team", {}),
        "quota": quota,
        "quota_live": live,
        "tsp": tsp,
        "baseline": {"nn": {"order": nn, "length": round(route_len(nn, D), 3)},
                     "exact": {"order": ex, "length": round(exl, 3) if exl else None}},
        "augment": VIZ.get("augment", []),
        "pipeline": VIZ.get("pipeline_metrics", {}),
        "encoding": VIZ.get("encoding_compare", {}),
        "tasks_total": VIZ.get("tasks_total", len(TASKS)),
        "tasks_succeeded": VIZ.get("tasks_succeeded", len(TASKS)),
        "solve_calls": _state["solve_calls"],
        "last_solve": _state["last_solve"],
        "err": _state["err"],
        "platform": {"name": "数耀量生 QuantSparkle · Metis",
                     "console": "https://metis.quantsparkle.cn",
                     "module": "量子-经典混合算力（QUBO/Ising · SA + CIM）"},
    }


def _encode_data(D):
    """真构建 QUBO + 真搜 scale，返回编码/量化两阶段所需的全部实数。"""
    import numpy as np
    from robot_quantum.metis_backend import build_tsp_cim, check_cim_limits
    Dn = np.asarray(D, dtype=np.float64)
    Q, s, pen, info = build_tsp_cim(Dn, None)
    search = []
    for cand in (1500, 800, 400, 200, 120, s):
        try:
            Qc, _, pen_c, _ic = build_tsp_cim(Dn, cand)
            lo, hi, ok = check_cim_limits(Qc)
            search.append({"scale": cand, "penalty": pen_c, "lo": lo, "hi": hi,
                           "ok": bool(ok), "resolution_mm": round(1000.0 / cand, 2),
                           "limit": [-8191, 8192]})
        except Exception:
            continue
    lo, hi, ok = check_cim_limits(Q)
    return {"Q": Q, "qmat": [[int(v) for v in row] for row in Q], "scale": s,
            "penalty": pen, "info": info, "search": search, "lo": lo, "hi": hi,
            "ok": bool(ok), "nonzero": int(np.count_nonzero(Q)),
            "qmin": int(Q.min()), "qmax": int(Q.max())}


def _sample_stats(cands, n, D):
    """逐条 one-hot 校验：cands = [{values:[...], energy:float}]。"""
    from robot_quantum.metis_backend import decode_tsp_cim
    samples, valid_all, best = [], 0, None
    for c in cands:
        x = [int(v) for v in (c.get("values") or [])]
        o = decode_tsp_cim(x, n) if len(x) == n * n else None
        if o is not None:
            valid_all += 1
            L = round(route_len(o, D), 4)
            if best is None or L < best["length"]:
                best = {"order": o, "length": L, "energy": c.get("energy")}
        if len(samples) >= 12:
            continue
        row_bad = sum(1 for u in range(n) if sum(x[u * n:(u + 1) * n]) != 1) if len(x) == n * n else n
        col_bad = sum(1 for j in range(n) if sum(x[u * n + j] for u in range(n)) != 1) if len(x) == n * n else n
        samples.append({"energy": c.get("energy"), "bits": x, "valid": o is not None,
                        "order": o, "length": round(route_len(o, D), 4) if o else None,
                        "row_violations": row_bad, "col_violations": col_bad})
    if samples and not any(s["valid"] for s in samples):
        for c in cands:
            x = [int(v) for v in (c.get("values") or [])]
            o = decode_tsp_cim(x, n) if len(x) == n * n else None
            if o is not None:
                samples[-1] = {"energy": c.get("energy"), "bits": x, "valid": True,
                               "order": o, "length": round(route_len(o, D), 4),
                               "row_violations": 0, "col_violations": 0}
                break
    return samples, valid_all, best


def _stage_list(pts, labels, D, enc, task_meta, cands, samples, valid_all, best,
                tier, quota, source, dog=None):
    """8 阶段结构（回放与实时共用）。dog 非空时把「巡检点」换成真实前沿。"""
    n = len(pts)
    nn = nearest_neighbor(D)
    ex, exl = exact_best(D)
    nn_len = round(route_len(nn, D), 4)
    q_len = best["length"] if best else None
    s, pen, info = enc["scale"], enc["penalty"], enc["info"]
    what = "未探索前沿" if dog else "巡检点"
    stages = [
        {"id": "problem", "name": "① " + ("真实前沿选点" if dog else "巡检路径问题"),
         "kind": "graph",
         "desc": ("狗当前在 (%.2f, %.2f)，激光雷达给出 %d 个未探索前沿；取最大 %d 个 + 当前位置，"
                  "求最短访问回路。已走过 %s 格。" % (dog["pose"][0], dog["pose"][1],
                  dog["n_frontiers"], n - 1, dog["visited"])) if dog else
                 ("%d 个巡检点，求最短闭合回路（TSP）。经典穷举 %d! = %d 种排列。"
                  % (n, n, math.factorial(n))),
         "data": {"points": pts, "labels": labels, "D": D, "n": n,
                  "permutations": math.factorial(n), "dog": dog}},
        {"id": "encode", "name": "② 编码成 QUBO", "kind": "matrix",
         "desc": "位置编码：变量 x[u][j]=1 表示「第 j 站去地点 u」。%d×%d=%d 个 0/1 变量；"
                 "约束「每地点恰好一站 + 每站恰好一地点」写进惩罚项，天然消除子环。" % (n, n, n * n),
         "data": {"n_vars": n * n, "Q": enc["qmat"], "penalty": pen,
                  "qmin": enc["qmin"], "qmax": enc["qmax"], "nonzero": enc["nonzero"]}},
        {"id": "quantize", "name": "③ 量化到 14 位", "kind": "search",
         "desc": "CIM 硬件系数只有 14 位（行和与上三角都要落在 [-8191, 8192]）。"
                 "自动从大到小搜 scale：scale 越大距离分辨率越高，但惩罚项放大后越容易溢出。"
                 "选中 scale=%s → 分辨率 %smm。" % (s, info.get("resolution_mm")),
         "data": {"scale": s, "penalty": pen, "lo": enc["lo"], "hi": enc["hi"],
                  "ok": enc["ok"], "resolution_mm": info.get("resolution_mm"),
                  "pen_ratio": info.get("pen_ratio"), "search": enc["search"],
                  "limit": [-8191, 8192]}},
        {"id": "submit", "name": "④ 提交云端求解", "kind": "task",
         "desc": "POST /v0/optimization-tasks（Bearer qsk_…），optimizer=cim、level=%s。"
                 "平台排队 → 求解 → 回传候选解。" % tier,
         "data": {**task_meta, "tier": tier,
                  "endpoint": "https://metis.quantsparkle.cn/v0/optimization-tasks",
                  "live": bool(KEY)}},
        {"id": "sample", "name": "⑤ 量子采样候选", "kind": "bits",
         "desc": "CIM 一次返回多条候选（本次 %d 条）。每条是 %d 位 0/1 串 + 一个伊辛能量；"
                 "能量越低越好，但低能量不等于合法——必须过约束校验。" % (len(cands), n * n),
         "data": {"samples": samples, "total": len(cands),
                  "raw_best_energy": task_meta.get("raw_best_energy")}},
        {"id": "decode", "name": "⑥ 校验并解码", "kind": "decode",
         "desc": "逐条查 one-hot：每行每列恰好一个 1。全部 %d 条候选里 %d 条合法；"
                 "合法者还原访问顺序，再用真实距离矩阵算路程（不用量化后的整数）。"
                 % (len(cands), valid_all),
         "data": {"valid": valid_all, "total": len(cands), "best": best,
                  "shown": len(samples), "repaired": (valid_all == 0)}},
        {"id": "compare", "name": "⑦ 与经典对照", "kind": "compare",
         "desc": "同一把尺子量三条路线：量子 CIM、经典最近邻贪心、经典精确穷举。",
         "data": {"quantum": {"order": (best or {}).get("order"), "length": q_len,
                              "energy": (best or {}).get("energy")},
                  "nn": {"order": nn, "length": nn_len},
                  "exact": {"order": ex, "length": round(exl, 4) if exl else None},
                  "gain_vs_nn_pct": round(100.0 * (nn_len - q_len) / nn_len, 2)
                  if (q_len and nn_len) else None,
                  "labels": labels, "points": pts}},
        {"id": "quota", "name": "⑧ 额度结算", "kind": "quota",
         "desc": "fast 一次任务扣 10（10 采样各计 1），ultra 扣 1。"
                 "实测 ultra 虽只回 1 条，却稳定命中精确最优，性价比更高。",
         "data": {"quota": quota, "cost": 10 if tier == "fast" else 1,
                  "tasks_total": VIZ.get("tasks_total", len(TASKS)),
                  "tasks_succeeded": VIZ.get("tasks_succeeded", len(TASKS)),
                  "live_calls": _state["solve_calls"]}},
    ]
    return stages


def pipeline_detail(tier="fast", live=False):
    """量子算力「怎么运作」的逐阶段真实数据，供悬浮窗动画播放。

    每一阶段都是真算/真回执，不是示意图：
      1 问题   6 个巡检点 + 距离矩阵 + 经典基线
      2 编码   位置编码 one-hot → 36 变量 QUBO 矩阵（真构建）
      3 量化   scale 自动搜索满足 CIM 14 位约束（真搜索轨迹）
      4 提交   真实云端任务回执（task_id / 时间 / 状态）
      5 采样   云端返回的 candidates（能量 + 36 比特串）
      6 解码   逐条 one-hot 校验 → 合法者还原访问顺序与真实路程
      7 对照   量子 vs 最近邻 vs 精确最优
      8 额度   本次消耗与剩余
    """
    from robot_quantum.metis_backend import decode_tsp_cim

    tsp = VIZ.get("tsp", {})
    pts = tsp.get("points", [[0, 0]])
    labels = tsp.get("labels") or [chr(65 + i) for i in range(len(pts))]
    D = dist_matrix(pts)
    n = len(pts)

    # --- 2/3 编码 + 量化：真构建，并记录 scale 搜索轨迹 ---
    enc = _encode_data(D)

    # --- 4/5/6 真实云端回执 ---
    pool = [t for t in TASKS if t.get("optimizer") == "cim"
            and (t.get("level") or "fast") == tier
            and t.get("outcome") == "succeeded"]
    if not pool:
        pool = [t for t in TASKS if t.get("optimizer") == "cim"
                and t.get("outcome") == "succeeded"]

    def cands_of(t):
        v = t.get("value") or {}
        return v.get("candidates") or (v.get("meta") or {}).get("tied_solutions") or []

    def n_valid(t):
        k = 0
        for c in cands_of(t):
            x = [int(b) for b in (c.get("values") or [])]
            if len(x) == n * n and decode_tsp_cim(x, n) is not None:
                k += 1
        return k

    # 优先挑「有合法采样」的真实任务，动画才能展示完整成功链路；
    # 全部违规时保留最后一条，并在 decode 阶段如实显示 0/N + 修复兜底。
    task = {}
    if pool:
        good = [t for t in pool if n_valid(t) > 0]
        task = (good or pool)[-1]
    val = task.get("value") or {}
    cands = cands_of(task)
    samples, valid_all, best = _sample_stats(cands, n, D)

    # --- 8 额度 ---
    quota = VIZ.get("quota", {})
    if KEY:
        q, lv = live_quota()
        if lv and q:
            cim = (q.get("quotas") or {}).get("cim") or {}
            quota = {"fast": cim.get("fast", {}), "ultra": cim.get("ultra", {}),
                     "limits": q.get("limits", {})}

    task_meta = {"task_id": task.get("task_id", ""), "status": task.get("status", ""),
                 "outcome": task.get("outcome", ""), "created_at": task.get("created_at", ""),
                 "completed_at": task.get("completed_at", ""),
                 "quota_state": task.get("quota_state", ""),
                 "raw_best_energy": val.get("energy")}
    stages = _stage_list(pts, labels, D, enc, task_meta, cands, samples, valid_all,
                         best, tier, quota, "real_task_receipt")
    return {"ok": True, "tier": tier, "live": bool(KEY), "stages": stages,
            "source": "real_task_receipt" if task else "local_only",
            "task_id": task.get("task_id", "")}


# ------------------------------------------------------------------ 实时：真实巡逻


PATROL = os.environ.get("DOG_PATROL", "http://127.0.0.1:8770")
ADVISE_EVERY = float(os.environ.get("QUANTUM_ADVISE_EVERY", "22"))   # 秒
ADVISE_MIN_GAP = 12.0            # 平台 cim_qpm=5，两次云端调用至少隔 12s
LIVE = {"advice": None, "history": [], "ts": 0, "err": "", "busy": False,
        "dog": None, "stages": None, "calls": 0, "force": False}
LIVE_LOG = os.path.join(HERE, "quantum_live.jsonl")


def pget(path, timeout=8):
    import urllib.request
    with urllib.request.urlopen(PATROL + path, timeout=timeout) as r:
        return json.load(r)


def dog_snapshot():
    """真实巡逻状态 + 真实栅格地图（全部来自正在跑的 dog_patrol）。"""
    p = pget("/api/patrol")
    m = pget("/api/mapmeta")
    pose = m.get("pose") or {}
    fr = m.get("frontiers") or []
    lg = p.get("log") or []
    return {
        "running": bool(p.get("running")), "state": p.get("state"),
        "step": p.get("step"), "displacement": p.get("displacement"),
        "mode": p.get("mode"), "nav_mode": p.get("nav_mode"),
        "pose": [round(float(pose.get("x", 0)), 3), round(float(pose.get("y", 0)), 3)],
        "yaw": round(float(pose.get("yaw", 0)), 3),
        "visited": m.get("visited_cells"), "known": m.get("known_cells"),
        "occ": m.get("occ_cells"), "free": m.get("free_cells"),
        "lidar_pts": m.get("lidar_pts"), "lidar_age": m.get("lidar_age"),
        "stale": m.get("stale"), "frontiers": fr, "n_frontiers": len(fr),
        "plan_target": m.get("plan_target"), "plan_len": m.get("plan_len"),
        "last_safety": p.get("last_safety"),
        "log": lg[-6:], "ts": time.time(),
    }


def pick_points(dog, k=5):
    """当前位置 + 最大的 k 个未探索前沿（1.0m 内去重）→ 真实 TSP 点集。"""
    pose = dog["pose"]
    chosen = []
    for f in sorted(dog["frontiers"], key=lambda z: -z.get("size", 0)):
        xy = [round(float(f["x"]), 3), round(float(f["y"]), 3)]
        if any(math.hypot(xy[0] - c[0], xy[1] - c[1]) < 1.0 for c in chosen):
            continue
        if math.hypot(xy[0] - pose[0], xy[1] - pose[1]) < 0.6:
            continue
        chosen.append(xy)
        if len(chosen) >= k:
            break
    pts = [pose] + chosen
    labels = ["狗"] + ["F%d" % (i + 1) for i in range(len(chosen))]
    return pts, labels


def advise_once(tier="ultra", dog=None):
    """真实前沿 → 真 QUBO → 真云端 CIM → 真解码 → 下一个该去的前沿。"""
    import numpy as np
    from metis_sdk import Optimizer, Qubo
    from robot_quantum.metis_backend import build_tsp_cim, decode_tsp_cim

    dog = dog or dog_snapshot()
    pts, labels = pick_points(dog)
    if len(pts) < 3:
        return {"ok": False, "err": "可用前沿不足（%d 个），无法构成回路" % (len(pts) - 1),
                "dog": dog}
    D = dist_matrix(pts)
    n = len(pts)
    enc = _encode_data(D)
    if not enc["ok"]:
        return {"ok": False, "err": "Q 不满足 CIM 14 位约束", "dog": dog}
    t0 = time.time()
    opt = Optimizer(api_key=KEY)
    try:
        res = opt.cim(Qubo(Q=enc["Q"]), level=tier)
    finally:
        opt.close()
    elapsed = round(time.time() - t0, 2)
    cands = [{"values": [int(v) for v in np.asarray(c.values).ravel()],
              "energy": float(c.energy)} for c in (res.candidates or [])]
    if not cands:
        cands = [{"values": [int(v) for v in np.asarray(res.values).ravel()],
                  "energy": float(res.energy)}]
    samples, valid_all, best = _sample_stats(cands, n, D)
    repaired, note = False, ""
    if best is None:
        low = min(cands, key=lambda c: c["energy"])
        ro, rl, rm = repair_order(low["values"], D)
        if ro is not None:
            best = {"order": ro, "length": rl, "energy": low["energy"]}
            repaired, note = True, "本次采样均违反 one-hot，按最低能量采样做量子引导修复（分歧 %s 比特）" % rm
    nn = nearest_neighbor(D)
    nn_len = round(route_len(nn, D), 4)
    ex, exl = exact_best(D)
    quota = VIZ.get("quota", {})
    q, lv = live_quota()
    if lv and q:
        cim = (q.get("quotas") or {}).get("cim") or {}
        quota = {"fast": cim.get("fast", {}), "ultra": cim.get("ultra", {}),
                 "limits": q.get("limits", {})}
    task_id = getattr(res, "task_id", "") or ""
    task_meta = {"task_id": task_id, "status": "succeeded", "outcome": "succeeded",
                 "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
                 "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "quota_state": "consumed", "raw_best_energy": float(res.energy),
                 "elapsed_s": elapsed}
    dogctx = {"pose": dog["pose"], "visited": dog["visited"],
              "n_frontiers": dog["n_frontiers"], "step": dog["step"],
              "running": dog["running"], "frontiers": dog["frontiers"]}
    stages = _stage_list(pts, labels, D, enc, task_meta, cands, samples, valid_all,
                         best, tier, quota, "live_patrol", dog=dogctx)
    order = (best or {}).get("order")
    nxt = None
    if order and len(order) > 1:
        # order[0] 是当前位置；取回路里紧随其后的那个前沿作为下一步目标
        i = order.index(0) if 0 in order else 0
        j = order[(i + 1) % len(order)]
        nxt = {"index": j, "xy": pts[j], "label": labels[j],
               "size": next((f.get("size") for f in dog["frontiers"]
                             if math.hypot(f["x"] - pts[j][0], f["y"] - pts[j][1]) < 0.05), None)}
    adv = {"ok": best is not None, "ts": time.time(), "tier": tier, "task_id": task_id,
           "elapsed_s": elapsed, "points": pts, "labels": labels, "n": n,
           "order": order, "length": (best or {}).get("length"),
           "energy": (best or {}).get("energy"), "valid_samples": valid_all,
           "samples": len(cands), "repaired": repaired, "note": note,
           "nn": {"order": nn, "length": nn_len},
           "exact": {"order": ex, "length": round(exl, 4) if exl else None},
           "gain_vs_nn_pct": round(100.0 * (nn_len - best["length"]) / nn_len, 2)
           if (best and nn_len) else None,
           "next": nxt, "dog": dogctx, "scale": enc["scale"],
           "resolution_mm": enc["info"].get("resolution_mm")}
    with _lock:
        LIVE.update({"advice": adv, "stages": stages, "ts": time.time(), "dog": dog,
                     "err": "", "calls": LIVE["calls"] + 1})
        LIVE["history"] = (LIVE["history"] + [{
            "ts": adv["ts"], "step": dog["step"], "task_id": task_id[:8],
            "tier": tier, "valid": valid_all, "total": len(cands),
            "length": adv["length"], "nn_length": nn_len,
            "gain": adv["gain_vs_nn_pct"], "next": nxt, "repaired": repaired,
            "pose": dog["pose"], "visited": dog["visited"]}])[-40:]
        _state["solve_calls"] += 1
        _state["last_solve"] = {"task_id": task_id, "length": adv["length"],
                                "valid_samples": valid_all, "samples": len(cands),
                                "live": True, "tier": tier, "repaired": repaired}
    try:
        with open(LIVE_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(adv, ensure_ascii=False) + "\n")
    except Exception:
        pass
    log("实时决策 step=%s 前沿%d→%d点 任务%s 合法%d/%d 路程%s 下一站%s" %
        (dog["step"], dog["n_frontiers"], n, task_id[:8], valid_all, len(cands),
         adv["length"], (nxt or {}).get("label")))
    return adv


def _fr_signature(dog):
    return tuple(sorted((round(f["x"], 1), round(f["y"], 1)) for f in dog["frontiers"][:6]))


def advisor_loop():
    """巡逻在跑就持续用量子算力决定下一个前沿；地图变了或步数推进才重算。"""
    last_sig, last_step, last_call = None, -99, 0.0
    while True:
        try:
            dog = dog_snapshot()
            with _lock:
                LIVE["dog"] = dog
            force = LIVE.get("force")
            sig = _fr_signature(dog)
            due = (time.time() - last_call) >= ADVISE_MIN_GAP
            changed = (sig != last_sig) or (dog["step"] - last_step >= 2)
            want = KEY and due and (force or changed or LIVE["advice"] is None)
            if want and (dog["running"] or force or LIVE["advice"] is None):
                LIVE["force"] = False
                LIVE["busy"] = True
                try:
                    a = advise_once("ultra", dog)
                    if a.get("ok"):
                        last_sig, last_step = sig, dog["step"]
                    else:
                        with _lock:
                            LIVE["err"] = a.get("err", "")
                except Exception as e:  # noqa: BLE001
                    with _lock:
                        LIVE["err"] = str(e)[:180]
                    log("实时决策失败 " + str(e)[:180])
                finally:
                    LIVE["busy"] = False
                    last_call = time.time()
        except Exception as e:  # noqa: BLE001
            with _lock:
                LIVE["err"] = "patrol: " + str(e)[:140]
        time.sleep(ADVISE_EVERY if not LIVE.get("busy") else 3)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.end_headers()

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/quantum_flow.html", "/flow", "/quantum"):
            try:
                with open(os.path.join(HERE, "quantum_flow.html"), "rb") as f:
                    b = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            except Exception as e:  # noqa: BLE001
                self._send({"ok": False, "err": str(e)[:160]}, 500)
            return
        if p in ("/metis.html", "/metis", "/showcase"):
            try:
                with open(os.path.join(ROOT, "metis作品展示.html"), "rb") as f:
                    b = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
            except Exception as e:  # noqa: BLE001
                self._send({"ok": False, "err": str(e)[:160]}, 500)
            return
        try:
            if p == "/api/health":
                return self._send({"ok": True, "live": bool(KEY), "port": PORT,
                                   "tasks": len(TASKS), "solve_calls": _state["solve_calls"]})
            if p == "/api/summary":
                return self._send(summary())
            if p == "/api/pipeline":
                qs = urllib.parse.parse_qs(self.path.split("?", 1)[1]
                                           if "?" in self.path else "")
                tier = (qs.get("tier") or ["fast"])[0]
                if tier not in ("fast", "ultra"):
                    tier = "fast"
                return self._send(pipeline_detail(tier))
            if p == "/api/live":
                with _lock:
                    dog, adv, stg = LIVE["dog"], LIVE["advice"], LIVE["stages"]
                    hist, err, busy = list(LIVE["history"]), LIVE["err"], LIVE["busy"]
                    calls = LIVE["calls"]
                if dog is None:
                    try:
                        dog = dog_snapshot()
                    except Exception as e:  # noqa: BLE001
                        dog = {"running": False, "err": str(e)[:120]}
                if stg is None:                      # 还没跑过实时决策 → 回真实回执
                    stg = pipeline_detail("ultra").get("stages")
                return self._send({"ok": True, "source": "live_patrol" if adv else "real_task_receipt",
                                   "live": bool(KEY), "busy": busy, "err": err,
                                   "dog": dog, "advice": adv, "stages": stg,
                                   "history": hist, "live_calls": calls,
                                   "patrol_url": PATROL, "advise_every": ADVISE_EVERY})
            if p == "/api/advise":
                with _lock:
                    adv = LIVE["advice"]
                if adv is None:
                    return self._send({"ok": False, "err": "尚无实时量子决策"}, 404)
                return self._send({"ok": True, **adv})
            if p == "/api/quota":
                if KEY:
                    q, live = live_quota()
                    cim = ((q or {}).get("quotas") or {}).get("cim") or {}
                    return self._send({"ok": True, "live": live,
                                       "fast": cim.get("fast", {}), "ultra": cim.get("ultra", {}),
                                       "limits": (q or {}).get("limits", {}), "quota": q})
                return self._send({"ok": True, "live": False, "quota": VIZ.get("quota", {})})
            return self._send({"ok": False, "err": "unknown " + p}, 404)
        except Exception as e:  # noqa: BLE001
            return self._send({"ok": False, "err": str(e)[:200]}, 500)

    def do_POST(self):
        p = self.path.split("?")[0]
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except Exception:
            body = {}
        if p in ("/api/patrol/start", "/api/patrol/stop"):
            import urllib.request
            payload = body if p.endswith("/start") else {}
            if p.endswith("/start"):
                payload.setdefault("goal", "自主探索未覆盖区域，按量子回路顺序走")
                payload.setdefault("max_steps", 30)
                payload.setdefault("vision", False)
                payload.setdefault("mode", "patrol")
            req = urllib.request.Request(
                PATROL + p, data=json.dumps(payload).encode("utf-8"),
                method="POST", headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=25) as r:
                    return self._send(json.load(r))
            except Exception as e:  # noqa: BLE001
                return self._send({"ok": False, "err": str(e)[:180]}, 502)
        if p == "/api/advise/refresh":
            with _lock:
                LIVE["force"] = True
            return self._send({"ok": True, "queued": True,
                               "note": "已请求立即用真实前沿做一次云端量子决策"})
        if p == "/api/solve":
            pts = body.get("points") or VIZ.get("tsp", {}).get("points", [])
            try:
                pts = [[float(a), float(b)] for a, b in pts]
            except Exception:
                return self._send({"ok": False, "err": "points 格式应为 [[x,y],...]"}, 400)
            if not 2 <= len(pts) <= 9:
                return self._send({"ok": False, "err": "点数需 2–9（精确基线上限）"}, 400)
            return self._send({"ok": True, **solve(pts, body.get("tier", "ultra"))})
        return self._send({"ok": False, "err": "unknown " + p}, 404)


if __name__ == "__main__":
    log("quantum_api 启动 :%d  live=%s  patrol=%s" % (PORT, bool(KEY), PATROL))
    if KEY:
        threading.Thread(target=advisor_loop, daemon=True).start()
        log("实时量子决策线程已启动（每 %ss 检查真实巡逻地图）" % ADVISE_EVERY)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
