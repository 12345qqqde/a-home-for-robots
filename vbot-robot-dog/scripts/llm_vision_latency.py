# -*- coding: utf-8 -*-
"""llm_vision_latency.py —— 带双图 + reasoning_effort=low 的真实延迟（3 次）。"""
import base64
import io
import json
import os
import subprocess
import time
import urllib.request

KEY = os.environ.get("OPENDEV_KEY", "")
BASE = "https://api.openai-next.com/v1"
CURL = "curl.exe" if os.name == "nt" else "curl"
TMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vl_req.json")
OP = urllib.request.build_opener(urllib.request.ProxyHandler({}))

cam = OP.open("http://127.0.0.1:8766/api/left.jpg", timeout=30).read()
mapp = OP.open("http://127.0.0.1:8770/api/map", timeout=30).read()
print(f"相机 {len(cam)}B  地图 {len(mapp)}B")


def shrink(b, w, fmt, q=60):
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB")
    h = max(1, int(im.height * w / im.width))
    im = im.resize((w, h), Image.BILINEAR)
    o = io.BytesIO()
    if fmt == "JPEG":
        im.save(o, format=fmt, quality=q)
    else:
        im.save(o, format=fmt, optimize=True)
    return o.getvalue()


cam_s = shrink(cam, 384, "JPEG", 60)
map_s = shrink(mapp, 384, "PNG")
print(f"缩放后 相机 {len(cam_s)}B  地图 {len(map_s)}B")

TXT = "当前观测：8 扇区净空[7.2,5.3,5.4,5.2,5.3,1.1,1.0,6.9]m，门未见到。请决策下一步。"


def run(effort, cam_b, map_b, label):
    parts = [{"type": "text", "text": TXT},
             {"type": "text", "text": "图1 相机："},
             {"type": "image_url",
              "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(cam_b).decode()}},
             {"type": "text", "text": "图2 记忆地图："},
             {"type": "image_url",
              "image_url": {"url": "data:image/png;base64," + base64.b64encode(map_b).decode()}}]
    body = {"model": "gpt-6.1-sol",
            "messages": [{"role": "system", "content": "只回一个 JSON。"},
                         {"role": "user", "content": parts}],
            "max_tokens": 300, "temperature": 0.2}
    if effort:
        body["reasoning_effort"] = effort
    with open(TMP, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    t0 = time.time()
    r = subprocess.run([CURL, "-s", "-m", "120", "-A", "roborsi/1.0",
                        "--connect-timeout", "15",
                        "-H", "Content-Type: application/json",
                        "-H", f"Authorization: Bearer {KEY}",
                        "--data-binary", f"@{TMP}", BASE + "/chat/completions"],
                       capture_output=True)
    dt = time.time() - t0
    ok = r.returncode == 0 and b'"choices"' in r.stdout
    rt = pt = "?"
    if ok:
        try:
            u = json.loads(r.stdout.decode()).get("usage") or {}
            rt = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
            pt = u.get("prompt_tokens")
        except Exception:
            pass
    print(f"  {label:<38} {dt:6.2f}s ok={ok} prompt={pt} reasoning={rt}")
    return dt


print("\n=== 双图延迟（各 3 次） ===")
for k in range(3):
    run(None, cam, mapp, f"[{k}] 原图 + 默认 effort")
for k in range(3):
    run("low", cam_s, map_s, f"[{k}] 缩图384 + effort=low")
