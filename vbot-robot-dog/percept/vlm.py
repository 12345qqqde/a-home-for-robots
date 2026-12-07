# -*- coding: utf-8 -*-
"""percept/vlm.py — 视觉理解客户端（OpenDev 网关，OpenAI 兼容，curl.exe 中转）

网关坑（历史实测）：urllib 会被本机安全软件中止；PowerShell -d 会破坏 JSON。
所以统一走 curl.exe + body 文件 + 正常 User-Agent。
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time

BASE = os.environ.get("VLM_BASE", "https://api.openai-next.com/v1")
MODEL = os.environ.get("VLM_MODEL", "gpt-6.2-sol")
def _load_key():
    # 密钥不入仓（审计#3）：环境变量 OPENDEV_KEY，或 %USERPROFILE%\.dog_dev_key
    k = os.environ.get("OPENDEV_KEY")
    if k:
        return k
    try:
        with open(os.path.join(os.path.expanduser("~"), ".dog_dev_key"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


KEY = _load_key()
UA = "roborsi/1.0 (+https://github.com/nssmd/RoboRSI)"


def chat_json(image_jpeg: bytes, prompt: str, system: str = "", model: str = MODEL,
              timeout: int = 90, retries: int = 2):
    """发一张图 + 提示词，返回 (text, info)。失败抛 RuntimeError。"""
    b64 = base64.b64encode(image_jpeg).decode("ascii")
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({
        "role": "user",
        "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ],
    })
    payload = {"model": model, "messages": messages, "max_tokens": 700, "temperature": 0.2}
    last = None
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
                body = fh.name
            try:
                r = subprocess.run(
                    ["curl.exe", "-s", "-m", str(timeout), "-X", "POST", BASE.rstrip("/") + "/chat/completions",
                     "-H", "Authorization: Bearer " + KEY,
                     "-H", "Content-Type: application/json",
                     "-H", "User-Agent: " + UA,
                     "-d", "@" + body],
                    capture_output=True, timeout=timeout + 15)
            finally:
                try:
                    os.unlink(body)
                except OSError:
                    pass
            out = r.stdout.decode("utf-8", "replace").strip()
            if not out:
                raise RuntimeError("空响应: " + r.stderr.decode("utf-8", "replace")[:200])
            data = json.loads(out)
            if "error" in data:
                raise RuntimeError("网关错误: " + str(data["error"])[:300])
            msg = (data.get("choices") or [{}])[0].get("message") or {}
            text = msg.get("content") or ""
            return text, {"model": data.get("model"), "elapsed": round(time.perf_counter() - t0, 2),
                          "usage": data.get("usage", {})}
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("VLM 失败: %s" % last)


if __name__ == "__main__":
    import sys
    img = open(sys.argv[1] if len(sys.argv) > 1 else r"D:\视觉抓取\percept\_probe.jpg", "rb").read()
    q = sys.argv[2] if len(sys.argv) > 2 else "图里有什么？一句话描述。"
    t, info = chat_json(img, q)
    print(info)
    print(t)
