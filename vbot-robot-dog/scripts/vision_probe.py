"""实测 gpt-6-astra 到底能不能看图：拿狗的真相机帧，base64 塞进 image_url。
不猜，直接问模型画面里有什么，再和我们已知的场景对照。
"""
import base64, json, os, subprocess, sys, time, urllib.request

KEY = os.environ.get("OPENDEV_KEY") or open(
    os.path.join(os.path.expanduser("~"), ".dog_dev_key")).read().strip()
if not KEY:
    sys.exit("缺少 OPENDEV_KEY（环境变量或 %USERPROFILE%\\.dog_dev_key）")
BASE = os.environ.get("LLM_BASE", "https://api.openai-next.com/v1")
MODEL = os.environ.get("LLM_MODEL", "gpt-6-astra")
IMG = os.environ.get("IMG_URL", "http://127.0.0.1:8901/api/left.jpg")

t = time.time()
raw = urllib.request.urlopen(IMG, timeout=20).read()
print("frame %s  %d B  %d ms" % (IMG, len(raw), (time.time() - t) * 1000))
open(r"D:\视觉抓取\inspect\_vision_probe.jpg", "wb").write(raw)
b64 = base64.b64encode(raw).decode()

body = {
    "model": MODEL,
    "messages": [{
        "role": "user",
        "content": [
            {"type": "text", "text":
             "这是机器狗左目相机的实时画面。只用 JSON 回答，不要别的字："
             '{"scene":"一句话描述","obstacles":[{"what":"物体","where":"左/中/右","dist_m":估计距离}],'
             '"glass_or_mirror":true/false,"thin_objects":["细杆/椅腿/门框之类"],'
             '"walkable_direction":"左/中/右/无","door_visible":true/false}'},
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ],
    }],
    "max_tokens": 500,
}
payload = json.dumps(body).encode()
print("payload %.1f KB" % (len(payload) / 1024))

t = time.time()
p = subprocess.run(
    ["curl", "-sS", "--max-time", "90", "-X", "POST", BASE + "/chat/completions",
     "-H", "Content-Type: application/json",
     "-H", "Authorization: Bearer " + KEY,
     "--data-binary", "@-"],
    input=payload, capture_output=True)
ms = int((time.time() - t) * 1000)
out = p.stdout.decode("utf-8", "replace")
print("HTTP round trip %d ms" % ms)
try:
    j = json.loads(out)
except Exception:
    print("RAW:", out[:1500]); sys.exit(1)

if "error" in j:
    print("ERROR:", json.dumps(j["error"], ensure_ascii=False)[:900])
    sys.exit(2)

msg = (j.get("choices") or [{}])[0].get("message", {})
txt = msg.get("content") or ""
print("model:", j.get("model"))
print("usage:", json.dumps(j.get("usage"), ensure_ascii=False))
print("---- 模型回答 ----")
print(txt[:1800])