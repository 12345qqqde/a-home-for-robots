# -*- coding: utf-8 -*-
import io

p = r"D:\视觉抓取\_watchdog\monitor.py"
s = io.open(p, encoding="utf-8").read()
old = """        if FAKE_RE.search(cleanlow) and LIVE_RE.search(clean) and not contra_done:"""
new = """        if FAKE_RE.search(cleanlow) and LIVE_RE.search(clean) and not contra_done:
            if ext == ".json" and re.search(r"(_llm_req|payload|request|req\\.json|\\.req)", rel, re.I):
                continue  # LLM/接口请求体，不是人写的报告，不做“实时/模拟”矛盾判定"""
assert old in s, "anchor"
io.open(p, "w", encoding="utf-8").write(s.replace(old, new, 1))
print("contradiction payload guard added")
