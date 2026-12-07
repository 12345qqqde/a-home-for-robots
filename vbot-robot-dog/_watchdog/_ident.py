#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""会话身份：标题、首条用户输入、最近 2 条用户输入。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

out = []
for k, p in monitor.session_paths().items():
    evs = monitor.read_events(p)
    title = ""
    users = []
    for e in evs:
        t = e.get("type")
        d = e.get("data") or {}
        if t == "session/title":
            title = d.get("title") or title
        elif t == "user/message":
            txt = monitor.text_of(d).strip()
            if txt.startswith("Current runtime context") or txt.startswith("<system"):
                continue
            if txt:
                users.append(txt)
    out.append(f"## {k} {monitor.SIDS[k][:8]} events={len(evs)}\n  title={title!r}")
    out.append(f"  首条用户: {users[0][:220] if users else '-'}")
    for u in users[-2:]:
        out.append(f"  近期用户: {u[:200]}")
open(os.path.join(monitor.WD, "_ident.txt"), "w", encoding="utf-8").write("\n".join(out))
print("ok")
