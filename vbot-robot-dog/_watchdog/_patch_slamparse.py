# -*- coding: utf-8 -*-
"""修正 SLAM 字段解析：行有缩进且值后有逗号。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = '''                m = re.search(rf"^{key}:\\s*(.+?)\\s*$", slam_txt, re.M)'''
new = '''                m = re.search(rf"^\\s*{key}:\\s*(.+?),?\\s*$", slam_txt, re.M)'''
if old not in s:
    raise SystemExit("anchor")
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("ok")
