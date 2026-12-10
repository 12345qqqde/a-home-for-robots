# -*- coding: utf-8 -*-
"""本地探：不同点数 n 下 build_tsp_cim 能否满足 CIM 14 位约束（不花额度）。"""
import os
import sys

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "robot_quantum"))
sys.path.insert(0, ROOT)

from robot_quantum.metis_backend import build_tsp_cim, check_cim_limits  # noqa: E402

for n in (5, 6, 7, 8, 9):
    rng = np.random.default_rng(100 + n)
    pts = rng.uniform(0, 14, size=(n, 2))
    D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
    try:
        Q, s, pen, info = build_tsp_cim(np.asarray(D, dtype=np.float64), None)
        lo, hi, ok = check_cim_limits(Q)
        print("n=%d vars=%3d scale=%-6s pen=%-6s res_mm=%-7s ok=%-5s lo=%s hi=%s"
              % (n, Q.shape[0], s, pen, info.get("resolution_mm"), info.get("ok"), lo, hi))
    except Exception as e:  # noqa: BLE001
        print("n=%d ERR %s" % (n, str(e)[:120]))
