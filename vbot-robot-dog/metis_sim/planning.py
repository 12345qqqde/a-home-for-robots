"""metis_sim.planning —— 把"去哪扫、按什么顺序扫"编码成 QUBO（位置编码 TSP）

* `pick_pois(world)`：在自由空间里贪心选 k 个视野开阔的巡检点（覆盖式选点）
* `build_tsp_qubo(points)`：n 个点、n 个位置 -> n^2 个二元变量的 QUBO（对称整数矩阵）
* `solve_local_sa()`：本机模拟退火，不消耗任何云额度，用于离线调试/演示
* `solve_cloud_sa()`：同一份 QUBO 直接 POST 到 Metis 云端（SA，不耗 CIM 量子额度）；
  设置了 METIS_API_KEY 才会真正调用，否则返回 None 并在结果里注明原因
"""

import json
import math
import os
import random
import urllib.request

import numpy as np

from .world import World


# ---------------------------------------------------------------- 选点
def pick_pois(world, k=8, grid=0.5, min_rand=1.2, seed=7):
    rng = random.Random(seed)
    W, H = world.size
    cand = []
    x = 0.4
    while x < W - 0.4:
        y = 0.4
        while y < H - 0.4:
            if world.cell_free(x, y, pad=0.35):
                cand.append((x, y))
            y += grid
        x += grid
    if not cand:
        raise RuntimeError("no free cells")
    start = world.start[:2]
    pts = [min(cand, key=lambda p: (p[0] - start[0]) ** 2 + (p[1] - start[1]) ** 2)]
    while len(pts) < k:
        best, best_score = None, -1.0
        for p in cand:
            if min((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for q in pts) < min_rand ** 2:
                continue
            dmin = min(math.dist(p, q) for q in pts)
            if dmin > best_score and _line_free(world, pts[-1], p):
                best, best_score = p, dmin
        if best is None:
            break
        pts.append(best)
    return [list(map(float, p)) for p in pts]


def _line_free(world, a, b, step=0.15):
    d = math.dist(a, b)
    n = max(int(d / step), 1)
    for i in range(1, n):
        t = i / n
        x = a[0] + (b[0] - a[0]) * t
        y = a[1] + (b[1] - a[1]) * t
        if not world.cell_free(x, y, pad=0.2):
            return False
    return True


# ---------------------------------------------------------------- QUBO
def build_tsp_qubo(points, scale=5):
    """位置编码 TSP -> 对称整数矩阵 Q（能量 = diag 项 + 上三角成对项）"""
    n = len(points)
    nv = n * n
    Q = np.zeros((nv, nv), dtype=np.int64)
    pts = np.asarray(points, dtype=np.float64)

    def idx(i, j):
        return i * n + j

    dmax = float(np.max([math.dist(pts[i], pts[k]) for i in range(n) for k in range(n)])) + 1e-6
    # 归一化尺度：最长边 -> 200
    s = max(1, int(round(200.0 / dmax)))
    d = np.round(np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2) * s).astype(np.int64)

    P = min(4000, max(2000, int(n * d.max())))   # one-hot 惩罚：既压过距离项又不溢出 14 位

    # one-hot 约束：(Σx - 1)^2 = -Σx + 2Σ_{i<k} x_i x_k + 1
    for j in range(n):
        for i in range(n):
            Q[idx(i, j), idx(i, j)] += -P
        for i in range(n):
            for k in range(i + 1, n):
                Q[idx(i, j), idx(k, j)] += 2 * P
                Q[idx(k, j), idx(i, j)] += 2 * P
    # 距离项：第 j 个位置的 i 与第 j+1 个位置的 k 相邻
    for j in range(n):
        jn = (j + 1) % n
        for i in range(n):
            for k in range(n):
                if i == k:
                    continue
                a, b = idx(i, j), idx(k, jn)
                if a < b:
                    Q[a, b] += int(d[i, k])
                else:
                    Q[b, a] += int(d[i, k])
    assert np.abs(Q).max() < 8192, f"QUBO overflow: {np.abs(Q).max()}"
    return Q, {"n": n, "nvars": nv, "scale": s, "penalty": P, "dmax": dmax}


def qubo_energy(Q, x):
    x = np.asarray(x, dtype=np.int64)
    e = int(np.sum(np.diag(Q) * x))
    iu = np.triu_indices(len(x), 1)
    e += int(np.sum(Q[iu] * x[iu[0]] * x[iu[1]]))
    return e


def perm_to_bits(perm, n):
    x = np.zeros(n * n, dtype=np.int64)
    for j, i in enumerate(perm):
        x[i * n + j] = 1
    return x


def bits_to_perm(x, n):
    x = np.asarray(x).reshape(n, n)
    return [int(np.argmax(x[:, j])) for j in range(n)]


# ---------------------------------------------------------------- 本机 SA
def solve_local_sa(points, iters=8000, seed=3, reheat=False):
    """在排列空间直接退火（等价于在可行 one-hot 子空间里搜 QUBO 能量）；多 seed 取最优。"""
    n = len(points)
    pts = np.asarray(points, dtype=np.float64)
    D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)

    def length(perm):
        return float(sum(D[perm[j], perm[(j + 1) % n]] for j in range(n)))

    best_len, best_perm, hist_best = float("inf"), None, []
    for s in (seed, seed + 101, seed + 202):
        rng = random.Random(s)
        perm = list(range(n))
        rng.shuffle(perm)
        cur = length(perm)
        bl, bp = cur, perm[:]
        T0, T1 = 30.0, 0.05
        for it in range(iters):
            T = T0 * (T1 / T0) ** (it / iters)
            a, b = rng.sample(range(n), 2)
            cand = perm[:]
            cand[a], cand[b] = cand[b], cand[a]
            cl = length(cand)
            if cl < cur or rng.random() < math.exp(-(cl - cur) / max(T, 1e-6)):
                perm, cur = cand, cl
                if cur < bl:
                    bl, bp = cur, perm[:]
        if bl < best_len:
            best_len, best_perm = bl, bp
    Q, meta = build_tsp_qubo(points)
    x = perm_to_bits(best_perm, n)
    return {
        "order": best_perm,
        "length_m": round(best_len, 4),
        "energy": qubo_energy(Q, x),
        "qubo": meta,
        "method": "local-sa",
    }


def exact_tsp(points):
    """n ≤ 8 时穷举最优（给演示当参照）。"""
    import itertools
    n = len(points)
    if n > 8:
        return None
    pts = np.asarray(points, dtype=np.float64)
    D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    best_len, best_perm = float("inf"), None
    for perm in itertools.permutations(range(n)):
        if perm[0] != 0:
            continue
        L = float(sum(D[perm[j], perm[(j + 1) % n]] for j in range(n)))
        if L < best_len:
            best_len, best_perm = L, perm
    return round(best_len, 4), list(best_perm)


def nearest_neighbor(points):
    n = len(points)
    pts = np.asarray(points, dtype=np.float64)
    D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    cur, left = 0, set(range(1, n))
    order = [0]
    while left:
        nxt = min(left, key=lambda k: D[cur, k])
        order.append(nxt)
        left.remove(nxt)
        cur = nxt
    return order, float(sum(D[order[j], order[(j + 1) % n]] for j in range(n)))


# ---------------------------------------------------------------- Metis 云端 SA
METIS_BASE = "https://metis.quantsparkle.cn"


def solve_cloud_sa(Q, timeout=120):
    """把同一份 QUBO 提交到 Metis 云端 SA（经典求解器，不耗 CIM 额度）。

    需要环境变量 METIS_API_KEY（qsk_ 开头）。没有 key 返回 None + 原因，不抛错。
    """
    key = os.environ.get("METIS_API_KEY", "").strip()
    if not key:
        return None, "METIS_API_KEY 未设置（可先看本地 SA 结果；拿到 key 后同一份 QUBO 直接提交云端）"
    nv = Q.shape[0]
    payload = {
        "type": "qubo",
        "matrix": Q.tolist(),
        "optimizer": "sa",
        "sample_number": 10,
    }
    try:
        req = urllib.request.Request(
            f"{METIS_BASE}/v0/optimization-tasks",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            task = json.loads(r.read().decode())
        tid = task.get("id") or task.get("task_id")
        if not tid:
            return None, f"提交返回异常：{task}"
        import time
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(2)
            req2 = urllib.request.Request(
                f"{METIS_BASE}/v0/optimization-tasks/{tid}",
                headers={"Authorization": f"Bearer {key}"},
            )
            with urllib.request.urlopen(req2, timeout=20) as r2:
                cur = json.loads(r2.read().decode())
            st = (cur.get("status") or "").lower()
            if st in ("succeeded", "success", "completed", "done"):
                return cur, None
            if st in ("failed", "killed", "cancelled", "canceled"):
                return None, f"云端任务 {tid} 状态 {st}：{cur}"
        return None, f"云端任务 {tid} 超时"
    except Exception as e:  # noqa: BLE001
        return None, f"云端调用失败：{e}"


# ---------------------------------------------------------------- 一步到位
def plan(world, k=8, iters=8000, use_cloud=True):
    pts = pick_pois(world, k=k)
    res = solve_local_sa(pts, iters=iters)
    nn_order, nn_len = nearest_neighbor(pts)
    ex = exact_tsp(pts)
    out = {
        "points": pts,
        "order": res["order"],
        "length_m": res["length_m"],
        "nearest_neighbor_m": round(nn_len, 4),
        "improvement_pct": round((nn_len - res["length_m"]) / nn_len * 100, 2) if nn_len else 0.0,
        "exact_m": ex[0] if ex else None,
        "qubo": res["qubo"],
        "energy": res["energy"],
        "method": "local-sa（同款 QUBO 可提交 Metis 云端 SA）",
        "cloud": None,
    }
    if use_cloud:
        Q, _ = build_tsp_qubo(pts)
        cloud, err = solve_cloud_sa(Q)
        if cloud is not None:
            out["cloud"] = {"task": cloud.get("id") or cloud.get("task_id"), "status": cloud.get("status")}
            out["method"] = "metis-cloud-sa"
        else:
            out["cloud"] = {"error": err}
    return out


if __name__ == "__main__":
    w = World("warehouse")
    r = plan(w)
    print(json.dumps({k: v for k, v in r.items() if k != "history"}, ensure_ascii=False, indent=1))
    print("order:", r["order"], "len:", r["length_m"], "nn:", r["nearest_neighbor_m"],
          "improve:", r["improvement_pct"], "%", "energy:", r["energy"])
