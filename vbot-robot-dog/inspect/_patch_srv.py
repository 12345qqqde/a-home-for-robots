# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("MAX_D = 4.6", "MAX_D = 4.2")
s = s.replace('http_get(DOG + "/api/state", 8)', 'http_get(DOG + "/api/state", 20)')
io.open(p, "w", encoding="utf-8").write(s)
print("MAX_D 4.2:", "MAX_D = 4.2" in s, "| timeout20:", '"/api/state", 20' in s)
