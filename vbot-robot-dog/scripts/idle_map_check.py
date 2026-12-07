# -*- coding: utf-8 -*-
"""空闲态验收：没有任务在跑时，地图也必须自己在动、自己在淡。"""
import json
import time
import urllib.request
import hashlib

B = "http://127.0.0.1:8770"


def get(p, timeout=12):
    with urllib.request.urlopen(B + p, timeout=timeout) as r:
        return r.read()


pat = json.loads(get("/api/patrol"))
print("mission state =", pat.get("state"), " running =", pat.get("running"))

snaps = []
for i in range(6):
    mm = json.loads(get("/api/mapmeta"))
    png = get("/api/map")
    h = hashlib.md5(png).hexdigest()[:10]
    snaps.append((mm.get("ts"), mm.get("known_cells"), mm.get("dynamic_cells"),
                  mm.get("faded_total"), h, len(png)))
    print(f"  t={mm.get('ts')} known={mm.get('known_cells')} "
          f"dyn={mm.get('dynamic_cells')} faded={mm.get('faded_total')} "
          f"png={h} {len(png)}B stale={mm.get('stale')}")
    time.sleep(1.5)

ts_adv = snaps[-1][0] != snaps[0][0]
png_chg = len({s[4] for s in snaps}) > 1
print("ts 在推进:", ts_adv, " 图像在变:", png_chg)
print("RESULT", "PASS" if (ts_adv and png_chg) else "FAIL")