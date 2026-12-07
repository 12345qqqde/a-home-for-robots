# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = """        local = [x for x in (facts.get("local_maps") or [])
                 if x.get("name") == "dog_map.json" and x.get("age", 10 ** 9) <= 1800]
        if not mf:"""
new = """        local = [x for x in (facts.get("local_maps") or [])
                 if x.get("name") == "dog_map.json" and x.get("age", 10 ** 9) <= 1800]
        sims = [x for x in local if x.get("dir") == "map_sim"]
        reals = [x for x in local if x.get("dir") != "map_sim" and x.get("known")]
        if not mf:"""
assert old in s, "anchor not found"
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("defs added")
