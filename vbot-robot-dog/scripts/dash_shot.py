# -*- coding: utf-8 -*-
"""dash_shot.py —— 用 playwright 打开监控大屏，等数据加载后截图并回报 DOM 指标。

用法: python dash_shot.py <url> <out.png> [wait_s]
"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8771/"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\视觉抓取\dash_shot.png"
WAIT = float(sys.argv[3]) if len(sys.argv) > 3 else 9.0

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1100})
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(URL, wait_until="domcontentloaded")
    time.sleep(WAIT)
    info = pg.evaluate("""() => {
      const t = s => (document.querySelector(s)||{}).textContent || '';
      const img = s => { const e=document.querySelector(s);
        return e ? {w:e.naturalWidth||e.width, h:e.naturalHeight||e.height,
                    ok:(e.naturalWidth||0)>1} : null; };
      return {
        title: document.title,
        mapImg: img('#mapImg'), mapEmpty: t('#mapEmpty').slice(0,80),
        left: img('#imgL'), right: img('#imgR'),
        logCount: document.querySelectorAll('#log > *, #logList > *, .logline').length,
        bodyLen: document.body.innerText.length,
        text: document.body.innerText.slice(0, 1200)
      };
    }""")
    pg.screenshot(path=OUT, full_page=True)
    print(json.dumps(info, ensure_ascii=False, indent=1))
    print("console errors:", errs[:5])
    print("saved:", OUT)
    b.close()
