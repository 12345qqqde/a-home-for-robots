# -*- coding: utf-8 -*-
"""vlm_gap_check.py —— 用 VLM 看狗的相机帧，确认用户留的口子（视觉侧证据）。"""
import sys, time
sys.path.insert(0, r"D:\视觉抓取")
from percept.vlm import chat_json

PROMPT = (
    "这是机器狗头部相机的实时画面。狗身宽约34厘米。"
    '只回答JSON：{"scene":"一句话描述画面",'
    '"opening":{"seen":true,"where":"画面左/中/右","looks_like":"门/通道口/空隙",'
    '"width_ratio":"口子宽度相对狗身宽的比例，如1.5倍","beyond":"口子后面能看到什么"},'
    '"obstacles":[{"what":"名称","where":"位置","dist_m":0.0}]}'
    "如果画面里没有口子就填 seen:false。"
)

img = open(sys.argv[1] if len(sys.argv) > 1 else r"D:\视觉抓取\inspect\exit_left.jpg", "rb").read()
t0 = time.time()
txt, info = chat_json(img, PROMPT, timeout=60, retries=1)
print("%.1fs  model=%s" % (time.time() - t0, info.get("model")))
with open(r"D:\视觉抓取\inspect\vlm_gap_out.txt", "w", encoding="utf-8") as f:
    f.write(txt)
try:
    import json as _j
    print(_j.dumps(_j.loads(txt[txt.find("{"):txt.rfind("}") + 1]), ensure_ascii=True))
except Exception as e:
    print("raw saved; parse fail:", e)
