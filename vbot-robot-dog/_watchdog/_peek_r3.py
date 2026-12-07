#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""三轮巡检：各会话最新 assistant 发言 + 全库 grep 关键词。"""
import json, sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import monitor

KEY = sys.argv[1] if len(sys.argv) > 1 else ""
out = []
for key, sid in monitor.SIDS.items():
    ev = monitor.read_events(monitor.session_paths()[key])
    if not ev:
        out.append(f"## {key} {sid[:8]} 解码失败")
        continue
    hits = []
    if KEY:
        for e in ev:
            s = json.dumps(e, ensure_ascii=False)
            if KEY in s:
                hits.append(s[:400])
    msgs = [e for e in ev if e.get("type") in ("text", "assistant_text", "assistant")
            and "content" in e and not e.get("kind")]
    out.append(f"## {key} {sid[:8]} 事件{len(ev)} 关键命中{len(hits)}")
    for h in hits[-4:]:
        out.append("  HIT " + h.replace("\n", " ")[:380])
    for m in msgs[-3:]:
        ts = time.strftime("%H:%M:%S", time.localtime(m.get("ts") or 0))
        c = str(m.get("content"))[:600].replace("\n", " ")
        out.append(f"  [{ts}] {c}")
open(os.path.join(monitor.WD, "_peek_r3.txt"), "w", encoding="utf-8").write("\n".join(out))
print("ok", len(out))

