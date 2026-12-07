# -*- coding: utf-8 -*-
"""列出各会话里 target 词相关的工具调用与时间，用于归属核实。"""
import io, json, os, sys, time

SIDS = {
    "A": "session-2598d0e7-fc37-44b2-9bde-5dc17ac49147",
    "B": "session-5845212d-f37d-4d81-9f25-da4c56ceb724",
    "C": "session-19f1f529-73d0-4963-9eca-7f5350b2a5b5",
}
base = os.path.expanduser(r"~/.dsh/sessions/--D-~89C6~89C9~6293~53D6--")
needle = sys.argv[1] if len(sys.argv) > 1 else "server.py"
out = []
import zstandard
for k, sid in SIDS.items():
    f = os.path.join(base, sid, "session.v4.jsonl.zstd")
    if not os.path.exists(f):
        continue
    with open(f, "rb") as fh:
        txt = zstandard.ZstdDecompressor().stream_reader(fh).read().decode("utf-8", "replace")
    for ln in txt.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            e = json.loads(ln)
        except Exception:
            continue
        if e.get("type") != "tool/call":
            continue
        d = e.get("data", {})
        nm = d.get("name") or ""
        a = d.get("arguments") or d.get("args") or ""
        if needle in a:
            ts = e.get("time", 0) / 1000.0
            out.append(f"{k} @{time.strftime('%H:%M:%S', time.localtime(ts))} {nm} :: {a[:400]}")
io.open(r"D:\视觉抓取\_watchdog\_attr.txt", "w", encoding="utf-8").write("\n".join(out))
print("ok", len(out))
