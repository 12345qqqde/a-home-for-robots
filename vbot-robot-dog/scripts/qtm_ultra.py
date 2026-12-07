# -*- coding: utf-8 -*-
"""ultra 档单次采样质量对照（消耗 1 次 ultra 额度）。"""
import json
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, r"D:\视觉抓取\scripts")
from qtm_tune import run  # noqa: E402

rec = run(None, 2.0, "ultra")
print(json.dumps(rec, ensure_ascii=False), flush=True)
with open(r"D:\视觉抓取\percept\qtm_ultra.json", "w", encoding="utf-8") as f:
    json.dump(rec, f, ensure_ascii=False, indent=1)
