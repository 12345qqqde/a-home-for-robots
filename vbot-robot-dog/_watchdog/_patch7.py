# -*- coding: utf-8 -*-
"""进程重启后从 claims.jsonl 回填 _CLAIM_SEEN，避免同一句被反复记录。"""
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()

old = "_CLAIM_SEEN = set()"
new = '''_CLAIM_SEEN = set()
try:
    for _ln in open(os.path.join(WD, "claims.jsonl"), encoding="utf-8-sig"):
        _r = json.loads(_ln)
        if _r.get("hash"):
            _CLAIM_SEEN.add((_r.get("sid"), _r["hash"]))
except Exception:
    pass'''
assert old in s
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("claims seen seeded")
