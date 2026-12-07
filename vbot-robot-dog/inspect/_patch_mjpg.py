# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
before = s
s = s.replace('self._mjpg(TWIN.imgL); return', 'self._mjpg("imgL"); return')
s = s.replace('self._mjpg(TWIN.imgR); return', 'self._mjpg("imgR"); return')
s = s.replace('self._mjpg(TWIN.depth); return', 'self._mjpg("depth"); return')
io.open(p, "w", encoding="utf-8").write(s)
print("changed:", before != s)
print([ln.strip() for ln in s.splitlines() if "_mjpg(" in ln])
