# -*- coding: utf-8 -*-
"""探 fast / ultra 在不同点数下的合法采样率（真实花钱，小样本）。

只跑到能看出趋势为止：n=5 各 2 次。若 fast n=5 合法率明显更高，
就把 burn 的 fast 档改成 n=5，减少"花额度但拿不到有效解"的浪费。
"""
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

for n, tier in ((5, "fast"), (5, "ultra")):
    for k in range(2):
        rng = np.random.default_rng(500 + k)
        pts = rng.uniform(0, 12, size=(n, 2))
        D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
        Q, s, pen, info = build_tsp_cim(np.asarray(D, dtype=np.float64), None)
        kw = {"sample_number": 10} if tier == "fast" else {}
        opt = Optimizer(api_key=KEY)
        try:
            res = opt.cim(Qubo(Q=Q), level=tier, **kw)
        finally:
            opt.close()
        cands = list(res.candidates or [])
        valid = sum(1 for c in cands
                    if decode_tsp_cim([int(v) for v in np.asarray(c.values).ravel()], n) is not None)
        print("n=%d %s scale=%s #%d → 合法 %d/%d energy=%.1f"
              % (n, tier, s, k, valid, len(cands), float(res.energy)), flush=True)
        time.sleep(13)
