# -*- coding: utf-8 -*-
"""STATE 的 curl 输出后补一个换行，否则 ===SLAM=== 会贴在 JSON 行尾导致分段失败。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = '''    "echo '===STATE==='; curl -s -m 5 http://127.0.0.1:8766/api/state; "'''
new = '''    "echo '===STATE==='; curl -s -m 5 http://127.0.0.1:8766/api/state; echo; "'''
if old not in s:
    raise SystemExit("anchor")
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("ok")
