# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()

old = """    try:
        os.makedirs(WD, exist_ok=True)
        json.dump(f, open(DOG_FACTS, "w", encoding="utf-8"), ensure_ascii=False)"""
new = """    # 巡逻服务(8770)自己维护的真机地图计数：真机自建图的第二证据源
    f["patrol_map_known"] = None
    f["patrol_state"] = None
    try:
        import urllib.request
        pj = json.loads(urllib.request.urlopen(
            "http://127.0.0.1:8770/api/patrol", timeout=8).read(200000).decode("utf-8"))
        pm = pj.get("map") or {}
        f["patrol_map_known"] = int(pm.get("known_cells") or 0) or None
        f["patrol_state"] = pj.get("state")
    except Exception:
        pass
    try:
        os.makedirs(WD, exist_ok=True)
        json.dump(f, open(DOG_FACTS, "w", encoding="utf-8"), ensure_ascii=False)"""
assert old in s, "anchor"
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("patrol evidence added")
