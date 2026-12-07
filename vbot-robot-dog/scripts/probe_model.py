# -*- coding: utf-8 -*-
"""probe_model.py —— 试哪些模型 id 能用，并测一次延迟。"""
import json
import os
import subprocess
import sys
import time

KEY = os.environ.get("OPENDEV_KEY", "")
BASE = "https://api.openai-next.com/v1"
CAND = ["gpt-6-astra", "gpt-6astra", "gpt-6.1-astra", "gpt-6.1astra",
        "gpt-6-ostra", "gpt-6ostra", "gpt6astra", "gpt-6.1-sol"]

if len(sys.argv) > 1:
    CAND = sys.argv[1:]

for m in CAND:
    body = json.dumps({"model": m, "max_tokens": 12,
                       "messages": [{"role": "user", "content": "say ok"}]})
    t0 = time.time()
    r = subprocess.run(["curl.exe", "-s", "-m", "60", "-A", "roborsi/1.0",
                        "-H", "Content-Type: application/json",
                        "-H", "Authorization: Bearer " + KEY,
                        "--data-binary", body, BASE + "/chat/completions"],
                       capture_output=True)
    dt = time.time() - t0
    out = r.stdout.decode("utf-8", "replace")
    ok = '"choices"' in out
    info = ""
    if ok:
        try:
            j = json.loads(out)
            u = j.get("usage") or {}
            info = "content=" + (j["choices"][0]["message"]["content"][:20].replace("\n", " "))
            info += f" tok={u.get('completion_tokens')}"
        except Exception:
            pass
    else:
        try:
            info = (json.loads(out).get("error") or {}).get("message", "")[:80]
        except Exception:
            info = out[:80]
    print(f"{m:<16} {dt:6.2f}s ok={ok}  {info}")
