# -*- coding: utf-8 -*-
"""探针：确认 Metis CIM 的计费口径 —— sample_number 是否线性计费。

只知道 fast=10、ultra=1（对应默认采样数），但 cim() 有 sample_number 参数。
如果 cost == sample_number，就能用一次任务花掉大量额度，不必排 81 次队。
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
from robot_quantum.metis_backend import build_tsp_cim

KEY = os.environ.get("METIS_API_KEY") or ""
if not KEY:
    raise SystemExit("METIS_API_KEY 未设置")


def quota():
    """额度走 REST（不是 SDK）：SDK 的 get_quota(team_slug) 签名和这里的调用口径不一致。"""
    import urllib.request
    slug = "team_fade27a1-ea69-4987-a352-a28f24b15dc3"
    req = urllib.request.Request(
        "https://metis.quantsparkle.cn/v0/teams/%s/quota" % slug,
        headers={"Authorization": "Bearer " + KEY})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def points(n, seed=7):
    rng = np.random.default_rng(seed)
    return rng.uniform(0, 12, size=(n, 2))


pts = points(6)
D = np.linalg.norm(pts[:, None, :] - pts[None, :, :], axis=2)
Q, s, pen, info = build_tsp_cim(D, None)
print("n_vars=%d scale=%s pen=%s res_mm=%s ok=%s" % (Q.shape[0], s, pen, info.get("resolution_mm"), info.get("ok")))

q0 = quota()
print("BEFORE", json.dumps(q0.get("quotas", q0), ensure_ascii=False)[:300])

for level, sn in (("fast", 10), ("fast", 25)):
    t0 = time.time()
    opt = Optimizer(api_key=KEY)
    try:
        kw = {} if sn is None else {"sample_number": sn}
        res = opt.cim(Qubo(Q=Q), level=level, **kw)
        print("%s sample_number=%s → task=%s cands=%d energy=%.2f %.1fs"
              % (level, sn, (getattr(res, "task_id", "") or "")[:8],
                 len(res.candidates or []), float(res.energy), time.time() - t0))
    except Exception as e:  # noqa: BLE001
        print("%s sample_number=%s → ERROR %s" % (level, sn, str(e)[:200]))
    finally:
        opt.close()
    time.sleep(13)   # cim_qpm=5

time.sleep(65)       # 额度查询有 ~1min 延迟
q1 = quota()
print("AFTER ", json.dumps(q1.get("quotas", q1), ensure_ascii=False)[:300])
