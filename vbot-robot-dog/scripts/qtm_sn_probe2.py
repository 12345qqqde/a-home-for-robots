# -*- coding: utf-8 -*-
"""定位 fast 档 sample_number 的可用上限（>上限会 INVALID_EXECUTOR_RESULT 但仍计费）。
二分式小步试：12 / 15 / 20 各一次，成功即停。"""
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
    return {k: (c.get(k) or {}).get("available") for k in ("fast", "ultra")}


pts = np.random.default_rng(23).uniform(0, 12, size=(6, 2))
D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
Q, s, pen, info = build_tsp_cim(D, None)
print("n_vars=%d scale=%s res_mm=%s" % (Q.shape[0], s, info.get("resolution_mm")))
print("BEFORE", json.dumps(quota(), ensure_ascii=False))

for sn in (12, 15):
    opt = Optimizer(api_key=KEY)
    try:
        res = opt.cim(Qubo(Q=Q), level="fast", sample_number=sn)
        print("fast sn=%d → OK cands=%d" % (sn, len(res.candidates or [])))
    except Exception as e:  # noqa: BLE001
        print("fast sn=%d → ERR %s" % (sn, str(e)[:80]))
    finally:
        opt.close()
    time.sleep(13)

time.sleep(70)
print("AFTER ", json.dumps(quota(), ensure_ascii=False))
