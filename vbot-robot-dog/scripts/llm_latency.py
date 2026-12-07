# -*- coding: utf-8 -*-
"""llm_latency.py —— 找出 GPT 每步 7~8s 花在哪：纯文本 / +相机 / +地图 / 降采样后。

用法: python llm_latency.py [http://127.0.0.1:8770]
"""
import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8770"
KEY = os.environ.get("OPENDEV_KEY", "")
LLM_BASE = "https://api.openai-next.com/v1"
MODEL = os.environ.get("LLM_MODEL", "gpt-6.1-sol")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CURL = "curl.exe" if os.name == "nt" else "curl"
TMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_lat_req.json")


def get(p, timeout=20):
    return OPENER.open(BASE + p, timeout=timeout).read()


def call(parts, max_tokens=400, label=""):
    body = {"model": MODEL,
            "messages": [{"role": "system", "content": "只回一个 JSON。"},
                         {"role": "user", "content": parts}],
            "max_tokens": max_tokens, "temperature": 0.2}
    with open(TMP, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)
    t0 = time.time()
    r = subprocess.run([CURL, "-s", "-m", "120", "-A", "roborsi/1.0",
                        "--connect-timeout", "15",
                        "-H", "Content-Type: application/json",
                        "-H", f"Authorization: Bearer {KEY}",
                        "--data-binary", f"@{TMP}",
                        LLM_BASE + "/chat/completions"], capture_output=True)
    dt = time.time() - t0
    ok = r.returncode == 0 and b'"choices"' in r.stdout
    out = ""
    if ok:
        try:
            j = json.loads(r.stdout.decode())
            out = (j["choices"][0]["message"]["content"] or "")[:60].replace("\n", " ")
            usage = j.get("usage") or {}
        except Exception:
            usage = {}
    else:
        usage = {}
    print(f"  {label:<34} {dt:6.2f}s  ok={ok}  usage={usage}  {out}")
    return dt


def shrink_jpeg(b, w):
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB")
    h = max(1, int(im.height * w / im.width))
    im = im.resize((w, h), Image.BILINEAR)
    o = io.BytesIO()
    im.save(o, format="JPEG", quality=60)
    return o.getvalue()


def shrink_png(b, w):
    from PIL import Image
    im = Image.open(io.BytesIO(b)).convert("RGB")
    h = max(1, int(im.height * w / im.width))
    im = im.resize((w, h), Image.BILINEAR)
    o = io.BytesIO()
    im.save(o, format="PNG", optimize=True)
    return o.getvalue()


print("拉取真机图像…")
cam = None
for u in ("http://127.0.0.1:8766/api/left.jpg", BASE + "/api/left.jpg"):
    try:
        cam = OPENER.open(u, timeout=25).read()
        if len(cam) > 1000:
            print(f"  相机来源 {u} {len(cam)}B")
            break
    except Exception as e:
        print(f"  {u} -> {type(e).__name__}")
if not cam or len(cam) < 1000:
    raise SystemExit("拿不到相机图")

mapp = None
for u in (BASE + "/api/map", "http://127.0.0.1:8766/api/map"):
    try:
        b = OPENER.open(u, timeout=25).read()
        if b[:4] == b"\x89PNG" and len(b) > 500:
            mapp = b
            print(f"  地图来源 {u} {len(b)}B")
            break
    except Exception as e:
        print(f"  {u} -> {type(e).__name__}")
if not mapp:
    import glob
    for f in sorted(glob.glob(r"D:\视觉抓取\robot_dog\robot_dog\map_real\*.png"),
                    key=os.path.getmtime)[-1:]:
        mapp = open(f, "rb").read()
        print(f"  地图来源本地文件 {f} {len(mapp)}B")
if not mapp:
    raise SystemExit("拿不到地图图")
print(f"  相机 {len(cam)}B  地图 {len(mapp)}B")

txt = {"type": "text", "text": "当前观测：8 扇区净空[7.2,5.3,5.4,5.2,5.3,1.1,1.0,6.9]m，"
                              "请决策下一步，回 {\"why\":\"…\",\"action\":\"forward\",\"dist\":0.5}"}

print("\n=== 延迟分解（每档 2 次） ===")
for k in range(2):
    call([txt], 400, f"[{k}] 纯文本 max_tokens=400")
for k in range(2):
    call([txt], 120, f"[{k}] 纯文本 max_tokens=120")
cam_b64 = base64.b64encode(cam).decode()
for k in range(2):
    call([txt, {"type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + cam_b64}}],
         400, f"[{k}] +原图相机 480x300 400tok")
cam_s = base64.b64encode(shrink_jpeg(cam, 384)).decode()
for k in range(2):
    call([txt, {"type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + cam_s}}],
         400, f"[{k}] +缩图相机 384 400tok")
cam_l = base64.b64encode(shrink_jpeg(cam, 384)).decode()
map_s = base64.b64encode(shrink_png(mapp, 384)).decode()
for k in range(2):
    call([txt,
          {"type": "text", "text": "图1 相机："},
          {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + cam_l}},
          {"type": "text", "text": "图2 记忆地图："},
          {"type": "image_url", "image_url": {"url": "data:image/png;base64," + map_s}}],
         400, f"[{k}] 相机384 + 地图384 400tok")
for k in range(2):
    call([txt,
          {"type": "text", "text": "图1 相机："},
          {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + cam_l}},
          {"type": "text", "text": "图2 记忆地图："},
          {"type": "image_url", "image_url": {"url": "data:image/png;base64," + map_s}}],
         150, f"[{k}] 相机384 + 地图384 150tok")
print("\n完成。")
