# -*- coding: utf-8 -*-
"""llm_tune.py —— 找一个更快的调用姿势：模型清单、reasoning_effort、stream。

背景：实测纯文本 81 token 也要 5.4~9.5s，说明瓶颈在模型侧（reasoning_tokens 43~125），
不是图片/prompt 大小。这里逐项试：reasoning_effort 降档、换快模型、流式首字时间。
"""
import json
import os
import subprocess
import time

KEY = os.environ.get("OPENDEV_KEY", "")
BASE = "https://api.openai-next.com/v1"
CURL = "curl.exe" if os.name == "nt" else "curl"
TMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_tune_req.json")

PROMPT = [{"role": "system", "content": "只回一个 JSON。"},
          {"role": "user", "content": "当前观测：8 扇区净空[7.2,5.3,5.4,5.2,5.3,1.1,1.0,6.9]m，"
                                      "请决策下一步，回 {\"why\":\"…\",\"action\":\"forward\",\"dist\":0.5}"}]


def post(path, body, timeout=120):
    with open(TMP, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    t0 = time.time()
    r = subprocess.run([CURL, "-s", "-m", str(timeout), "-A", "roborsi/1.0",
                        "--connect-timeout", "15",
                        "-H", "Content-Type: application/json",
                        "-H", f"Authorization: Bearer {KEY}",
                        "--data-binary", f"@{TMP}", BASE + path], capture_output=True)
    dt = time.time() - t0
    return dt, r.returncode, r.stdout


print("=== 可用模型（含 sol / fast / flash / lite 关键词） ===")
dt, rc, out = post("/models", {})
try:
    ids = [m["id"] for m in json.loads(out.decode()).get("data", [])]
    print(f"  共 {len(ids)} 个，耗时 {dt:.2f}s")
    for i in ids:
        low = i.lower()
        if any(k in low for k in ("sol", "fast", "flash", "lite", "mini", "turbo", "small", "air")):
            print("   *", i)
    if not ids:
        print("  (空)")
except Exception as e:
    print("  解析失败", e, out[:200])

print("\n=== reasoning_effort 档位（同一问题，各 2 次） ===")
for effort in (None, "minimal", "low", "none"):
    for k in range(2):
        body = {"model": "gpt-6.1-sol", "messages": PROMPT,
                "max_tokens": 300, "temperature": 0.2}
        if effort:
            body["reasoning_effort"] = effort
        dt, rc, out = post("/chat/completions", body)
        ok = rc == 0 and b'"choices"' in out
        rt = ct = "?"
        if ok:
            try:
                u = json.loads(out.decode())["usage"]
                rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
                ct = u.get("completion_tokens")
            except Exception:
                pass
        tag = effort or "默认"
        print(f"  [{k}] reasoning_effort={tag:<8} {dt:6.2f}s ok={ok} "
              f"completion={ct} reasoning={rt}")

print("\n=== 流式首字时间（判断是排队慢还是生成慢） ===")
body = {"model": "gpt-6.1-sol", "messages": PROMPT, "max_tokens": 300,
        "temperature": 0.2, "stream": True}
with open(TMP, "w", encoding="utf-8") as fh:
    json.dump(body, fh, ensure_ascii=False)
t0 = time.time()
p = subprocess.Popen([CURL, "-s", "-N", "-m", "120", "-A", "roborsi/1.0",
                      "-H", "Content-Type: application/json",
                      "-H", f"Authorization: Bearer {KEY}",
                      "--data-binary", f"@{TMP}", BASE + "/chat/completions"],
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
first = None
n = 0
for line in p.stdout:
    if line.startswith(b"data:") and b"[DONE]" not in line:
        n += 1
        if first is None:
            first = time.time() - t0
            print(f"  首字 {first:.2f}s")
p.wait()
print(f"  结束 总 {time.time()-t0:.2f}s  事件 {n} 个")
