# -*- coding: utf-8 -*-
"""修复 monitor.py 读 findings 时对 BOM 不兼容的问题（open(FINDINGS...) -> utf-8-sig）。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = 'open(FINDINGS, "r", encoding="utf-8")'
new = 'open(FINDINGS, "r", encoding="utf-8-sig")'
n = s.count(old)
s = s.replace(old, new)
io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("replaced", n)
