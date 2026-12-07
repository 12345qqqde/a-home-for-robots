# -*- coding: utf-8 -*-
p = r"D:\视觉抓取\scripts\exit_slot.py"
s = open(p, encoding="utf-8").read()
old = 'override_charge": True}'
new = 'override_charge": True, "raw": True}'
n = s.count(old)
s = s.replace(old, new)
open(p, "w", encoding="utf-8").write(s)
print("patched", n, "posts")
