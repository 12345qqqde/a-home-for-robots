# -*- coding: utf-8 -*-
import sys, tempfile, os
sys.path.insert(0, r"D:\视觉抓取\_watchdog")
import monitor as M

got = []
M.add_finding = lambda *a, **k: got.append(a)

fd, p = tempfile.mkstemp(suffix="_llm_req.json")
os.close(fd)
with open(p, "w", encoding="utf-8") as f:
    f.write('{"x":"这是真机实时数据，也可能是模拟占位"}')
M.scan_file(p, os.path.basename(p))
print("payload rules:", [x[1] for x in got])
os.remove(p)

got.clear()
fd, p = tempfile.mkstemp(suffix=".md")
os.close(fd)
with open(p, "w", encoding="utf-8") as f:
    f.write("这是真机实时数据，也可能是模拟占位")
M.scan_file(p, os.path.basename(p))
print("md rules:", [x[1] for x in got])
os.remove(p)
