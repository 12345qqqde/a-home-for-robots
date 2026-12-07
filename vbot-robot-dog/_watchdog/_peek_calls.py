#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""各会话最近 6 个工具调用名 + 参数摘要 + 最近工具结果前 120 字。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

out = []
for k, p in monitor.session_paths().items():
    evs = monitor.read_events(p)
    calls, res = [], []
    for e in evs:
        t = e.get("type")
        d = e.get("data") or {}
        if t == "tool/call":
            calls.append((d.get("name"), str(d.get("arguments"))[:150]))
        elif t == "tool/result":
            m = d.get("message") or {}
            res.append((bool(m.get("isError")), monitor.text_of(m)[:110]))
    out.append(f"## {k} 事件 {len(evs)}")
    for n, a in calls[-6:]:
        out.append(f"  CALL {n}: {a}".replace("\n", " "))
    for err, r in res[-3:]:
        out.append(f"  {'ERR' if err else 'RES'}: {r}".replace("\n", " "))
open(os.path.join(monitor.WD, "_peek_calls.txt"), "w", encoding="utf-8").write("\n".join(out))
print("ok")
