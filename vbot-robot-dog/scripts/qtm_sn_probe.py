# -*- coding: utf-8 -*-
"""探 fast 档 sample_number 的上限：计费 == sample_number，所以越大越快花完。"""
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
from robot_quantum.metis_backend import build_tsp_cim

KEY = os.environ.get("METIS_API_KEY") or ""
SLUG = "team_fade27a1-ea69-4987-a352-a28f24b15dc3"


def quota():
    import urllib.request
    req = urllib.request.Request(
        "https://metis.quantsparkle.cn/v0/teams/%s/quota" % SLUG,
        headers={"Authorization": "Bearer " + KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        q = json.loads(r.read().decode())
    c = q.get("quotas", {}).get("cim", {})
    return {k: {kk: vv for kk, vv in (c.get(k) or {}).items() if kk in ("available", "consumed")}
            for k in ("fast", "ultra")}


pts = np.random.default_rng(11).uniform(0, 12, size=(6, 2))
D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
Q, s, pen, info = build_tsp_cim(D, None)
print("n_vars=%d scale=%s res_mm=%s ok=%s" % (Q.shape[0], s, info.get("resolution_mm"), info.get("ok")))
print("BEFORE", json.dumps(quota(), ensure_ascii=False))

for sn in (20, 50):
    t0 = time.time()
    opt = Optimizer(api_key=KEY)
    try:
        res = opt.cim(Qubo(Q=Q), level="fast", sample_number=sn)
        print("fast sn=%d → OK cands=%d energy=%.1f %.1fs"
              % (sn, len(res.candidates or []), float(res.energy), time.time() - t0))
    except Exception as e:  # noqa: BLE001
        print("fast sn=%d → ERROR %s (%.1fs)" % (sn, str(e)[:160], time.time() - t0))
    finally:
        opt.close()
    time.sleep(14)

time.sleep(70)
print("AFTER ", json.dumps(quota(), ensure_ascii=False))
