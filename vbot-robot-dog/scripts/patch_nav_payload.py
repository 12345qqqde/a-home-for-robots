# -*- coding: utf-8 -*-
"""给 /api/patrol 载荷加 nav 字段，并给 dashboard 加 nav 角色配色。"""
import io
import sys

P = r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py"
s = io.open(P, encoding="utf-8").read()
key = '"llm_secs": list(LLM_TIMINGS[-8:]),'
print("llm_secs occurrences:", s.count(key))
if '"nav": dict(PT.nav_info)' not in s:
    i = s.find(key)
    if i < 0:
        print("ANCHOR NOT FOUND")
        sys.exit(1)
    j = s.index("\n", i) + 1
    indent = s[s.rindex("\n", 0, i) + 1:i]
    ins = indent + '"nav": dict(PT.nav_info),\n' + indent + '"nav_mode": PT.nav_mode,\n'
    s = s[:j] + ins + s[j:]
    io.open(P, "w", encoding="utf-8", newline="\n").write(s)
    print("payload patched")
else:
    print("payload already patched")

compile(s, P, "exec")
print("dog_patrol compile OK")

D = r"D:\视觉抓取\robot_dog\robot_dog\mission_dashboard.html"
h = io.open(D, encoding="utf-8").read()
if "role==='nav'" not in h and 'role === "nav"' not in h:
    anchor = "explorer"
    k = h.find(anchor)
    print("dashboard explorer anchor at", k)
print("dashboard bytes", len(h))