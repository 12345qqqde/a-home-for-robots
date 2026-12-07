import json, os, subprocess, sys
key = os.environ.get("OPENDEV_KEY", "")
base = os.environ.get("LLM_ENDPOINT", "https://api.openai-next.com/v1")
model = os.environ.get("LLM_MODEL", "gpt-6-astra")
print("key len", len(key), "base", base, "model", model)
body = {"model": model,
        "messages": [{"role": "user", "content": "只回复 ok"}],
        "max_tokens": 20, "reasoning_effort": "low"}
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_llm_probe.json")
open(p, "w", encoding="utf-8").write(json.dumps(body, ensure_ascii=False))
r = subprocess.run(["curl", "-s", "-m", "60", "-H", "Content-Type: application/json",
                    "-H", "Authorization: Bearer " + key,
                    "--data-binary", "@" + p, base.rstrip("/") + "/chat/completions"],
                   capture_output=True)
out = r.stdout.decode("utf-8", "replace")
print("rc", r.returncode)
print("RAW:", out[:900])
try:
    j = json.loads(out)
    print("KEYS:", list(j.keys()))
    if "choices" in j:
        print("content:", j["choices"][0]["message"]["content"][:200])
except Exception as e:
    print("parse err", e)
