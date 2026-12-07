"""视觉延迟能不能压下来：小图 + 短输出 + 低推理档，看能不能进 1Hz 监督环。"""
import base64, json, os, subprocess, time, urllib.request

KEY = os.environ.get("OPENDEV_KEY") or open(
    os.path.join(os.path.expanduser("~"), ".dog_dev_key")).read().strip()
if not KEY:
    raise SystemExit("缺少 OPENDEV_KEY（环境变量或 %USERPROFILE%\\.dog_dev_key）")
BASE = os.environ.get("LLM_BASE", "https://api.openai-next.com/v1")
raw = urllib.request.urlopen("http://127.0.0.1:8901/api/left.jpg", timeout=20).read()

# 用狗自己的缩放接口拿小图（不装 PIL）
small = None
for u in ("http://127.0.0.1:8901/api/left.jpg?w=320",
          "http://127.0.0.1:18769/api/left.jpg?w=320"):
    try:
        small = urllib.request.urlopen(u, timeout=15).read()
        print("small from", u, len(small), "B")
        break
    except Exception as e:
        print("no", u, str(e)[:60])
if small is None:
    small = raw

PROMPT = '只回JSON:{"dir":"左/中/右/无","near_m":最近障碍距离,"thin":true/false,"glass":true/false}'


def shot(tag, img, model, extra):
    b = {"model": model, "max_tokens": 120,
         "messages": [{"role": "user", "content": [
             {"type": "text", "text": PROMPT},
             {"type": "image_url", "image_url": {
                 "url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}}]}]}
    b.update(extra)
    t = time.time()
    p = subprocess.run(
        ["curl", "-sS", "--max-time", "70", "-X", "POST", BASE + "/chat/completions",
         "-H", "Content-Type: application/json", "-H", "Authorization: Bearer " + KEY,
         "--data-binary", "@-"], input=json.dumps(b).encode(), capture_output=True)
    ms = int((time.time() - t) * 1000)
    try:
        j = json.loads(p.stdout.decode("utf-8", "replace"))
        txt = (j.get("choices") or [{}])[0].get("message", {}).get("content", "")
        err = j.get("error")
        print("%-26s %6d ms  %s" % (tag, ms, (txt or json.dumps(err, ensure_ascii=False))[:220]))
    except Exception:
        print("%-26s %6d ms  RAW %s" % (tag, ms, p.stdout[:200]))


shot("small+low", small, "gpt-6-astra", {"reasoning_effort": "low"})
shot("small+minimal", small, "gpt-6-astra", {"reasoning_effort": "minimal"})
shot("full+low", raw, "gpt-6-astra", {"reasoning_effort": "low"})