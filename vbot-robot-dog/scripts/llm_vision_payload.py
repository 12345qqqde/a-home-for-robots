#!/usr/bin/env python3
"""构建多模态请求体，交给 curl 发送（urllib 对该网关被拦，curl 可通）。"""
import base64
import json
import sys

img = sys.argv[1]
out = sys.argv[2]
model = sys.argv[3] if len(sys.argv) > 3 else "gpt-6.1-sol"
question = sys.argv[4] if len(sys.argv) > 4 else (
    "你是机器狗巡逻大脑。看这张第一人称图像，用一句中文说明：前方能不能安全前进？"
    "有没有障碍物/台阶/人？如果有障碍，它在画面的左中右哪个位置？80字以内。")

b64 = base64.b64encode(open(img, "rb").read()).decode()
body = {
    "model": model,
    "messages": [{
        "role": "user",
        "content": [
            {"type": "text", "text": question},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
        ],
    }],
    "max_tokens": 300,
    "temperature": 0.2,
}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(body, fh, ensure_ascii=False)
print("payload bytes:", len(json.dumps(body)))
