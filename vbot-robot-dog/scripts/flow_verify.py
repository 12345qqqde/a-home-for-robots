#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""悬浮窗逐阶段验收：JS 报错 / 画布是否真画出东西 / 文案与指标 / 逐阶段截图。"""
import base64
import json
import os
import sys

from playwright.sync_api import sync_playwright

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "percept")
URL = "http://127.0.0.1:8911/flow"
errs = []

with sync_playwright() as pw:
    b = pw.chromium.launch()
    pg = b.new_page(viewport={"width": 440, "height": 780})
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)))
    pg.goto(URL, wait_until="networkidle")
    pg.wait_for_timeout(1500)

    info = pg.evaluate("""() => ({
      rail: document.querySelectorAll('#rail .st').length,
      src: document.querySelector('#src').textContent,
      team: document.querySelector('#team').textContent,
      title: document.querySelector('#stitle').textContent
    })""")
    print("初始:", json.dumps(info, ensure_ascii=False))

    for i in range(info["rail"]):
        pg.evaluate(f"""() => {{
          document.querySelectorAll('#rail .st')[{i}].click();
        }}""")
        pg.wait_for_timeout(2600)          # 让动画推进到接近完成
        r = pg.evaluate("""() => {
          const cv=document.querySelector('#cv');
          const c=cv.getContext('2d');
          const d=c.getImageData(0,0,cv.width,cv.height).data;
          let ink=0;
          for(let k=0;k<d.length;k+=4){ if(d[k+3]>8 && (d[k]>18||d[k+1]>26||d[k+2]>44)) ink++; }
          return {
            title: document.querySelector('#stitle').textContent,
            desc: document.querySelector('#sdesc').textContent.slice(0,90),
            metrics: [...document.querySelectorAll('#metrics .m')].map(m=>
              m.querySelector('span').textContent+'='+m.querySelector('b').textContent),
            ink, cw: cv.width, ch: cv.height,
            note: document.querySelector('#note').textContent
          };
        }""")
        print(f"[{i+1}] {r['title']} | ink={r['ink']} | {r['metrics']}")
        print(f"     {r['desc']}")
        if r["ink"] < 200:
            print("     !! 画布几乎空白")
        shot = pg.context.new_cdp_session(pg)
        img = shot.send("Page.captureScreenshot", {"format": "png"})
        p = os.path.join(OUT, f"shot_flow_s{i+1}.png")
        with open(p, "wb") as f:
            f.write(base64.b64decode(img["data"]))
    print("JS 错误:", errs[:8] if errs else "无")
    b.close()
