# -*- coding: utf-8 -*-
"""CIM 合法率调参：固定 scale，扫惩罚比，统计 10 采样中满足 one-hot 的个数与最短路程。
每次实验消耗 1 次 fast 额度。用法: python scripts/qtm_tune.py [ratios...]
"""
import json
import os
import sys
import time

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, r"D:\视觉抓取\robot_quantum")

import numpy as np
from metis_sdk import Optimizer, Qubo
from robot_quantum.metis_backend import build_tsp_cim, decode_tsp_cim, check_cim_limits

KEY = os.environ.get("METIS_API_KEY", "")
PTS = [[0, 0], [1.65, -1.65], [-1.2, 2.24], [-2.97, 1.93], [1.78, -0.19], [-1.18, -1.33]]
p = np.asarray(PTS, dtype=np.float64)
D = np.sqrt(((p[:, None, :] - p[None, :, :]) ** 2).sum(-1))
n = len(PTS)


def route_len(o):
    return sum(D[o[i], o[(i + 1) % n]] for i in range(n))


def run(scale, ratio, tier="fast"):
    Q, pen = build_tsp_cim(D, scale, ratio)[0], build_tsp_cim(D, scale, ratio)[2]
    lo, hi, ok = check_cim_limits(Q)
    if not ok:
        return {"scale": scale, "ratio": ratio, "ok": False, "lo": int(lo), "hi": int(hi)}
    t0 = time.time()
    opt = Optimizer(api_key=KEY)
    try:
        res = opt.cim(Qubo(Q=Q), level=tier)
    finally:
        opt.close()
    cands = list(res.candidates or [])
    valid, best = 0, None
    for c in cands:
        x = [int(v) for v in np.asarray(c.values).ravel()]
        o = decode_tsp_cim(x, n)
        if o is None:
            continue
        valid += 1
        L = route_len(o)
        if best is None or L < best[1]:
            best = (o, L)
    return {"scale": scale, "ratio": ratio, "tier": tier, "pen": int(pen), "ok": True,
            "samples": len(cands), "valid": valid,
            "order": best[0] if best else None,
            "length": round(best[1], 4) if best else None,
            "raw_energy": float(res.energy), "task": str(res.task_id)[:8],
            "elapsed": round(time.time() - t0, 2)}


if __name__ == "__main__":
    ratios = [float(x) for x in sys.argv[1:]] or [4.0, 8.0]
    out = []
    for r in ratios:
        # 惩罚越大越容易超 14 位，自动降 scale 直到合法
        s = 85
        while s > 10:
            Q, pen = build_tsp_cim(D, s, r)[0], build_tsp_cim(D, s, r)[2]
            if check_cim_limits(Q)[2]:
                break
            s -= 5
        rec = run(s, r)
        out.append(rec)
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        time.sleep(1.5)
    with open(r"D:\视觉抓取\percept\qtm_tune.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
