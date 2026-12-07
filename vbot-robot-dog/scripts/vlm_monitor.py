# -*- coding: utf-8 -*-
"""vlm_monitor.py — 用 VLM 描述狗当前左眼画面（监测用）。"""
import sys
sys.path.insert(0, r"D:\视觉抓取")
from percept.vlm import chat_json

img_path = sys.argv[1] if len(sys.argv) > 1 else r"D:\视觉抓取\inspect\monitor_left.jpg"
img = open(img_path, "rb").read()
prompt = ('This is the left camera frame of a quadruped robot dog. '
          'Answer ONLY JSON: {"what": "one sentence", '
          '"openings": [{"where": "direction like left/front/right", '
          '"how_far_m": 1.0, "looks_like": "desc"}], '
          '"person_visible": true}')
try:
    out = chat_json(img, prompt)
    print("VLM:", out[0][:600])
except Exception as e:
    print("VLM FAIL:", type(e).__name__, str(e)[:300])
