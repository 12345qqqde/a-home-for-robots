# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
n = 0

old = 'for d in ("map_out", "map_sim"):'
if old in s:
    s = s.replace(old, 'for d in ("map_out", "map_real", "map_sim"):', 1)
    n += 1

old = 'if (reals and reals[0].get("age", 10 ** 9) <= 300'
if old in s:
    s = s.replace(old, 'if (reals and reals[0].get("age", 10 ** 9) <= 900', 1)
    n += 1

io.open(p, "w", encoding="utf-8").write(s)
print("patches applied:", n)
