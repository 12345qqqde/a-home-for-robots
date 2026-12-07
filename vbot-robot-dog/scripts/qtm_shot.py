# -*- coding: utf-8 -*-
"""验证大屏「量子算力 · Metis」卡片：DOM 数值 + 路径画布是否真画出来 + 截图。"""
import json
import sys
import time

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8900/"
OUT = r"D:\视觉抓取\inspect\shot_qtm.png"
CROP = r"D:\视觉抓取\inspect\shot_qtm_card.png"

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)))
    pg.goto(URL, wait_until="domcontentloaded")
    time.sleep(9)
    info = pg.evaluate("""() => {
      const t = s => (document.querySelector(s)||{}).textContent || '';
      const cv = document.querySelector('#qCanvas');
      let ink = 0;
      if (cv) {
        const g = cv.getContext('2d');
        const d = g.getImageData(0,0,cv.width,cv.height).data;
        for (let i=3;i<d.length;i+=4) if (d[i]>8) ink++;
      }
      const r = (document.querySelector('#qtm')||{}).getBoundingClientRect;
      const box = r ? r.call(document.querySelector('#qtm')) : null;
      const gpt = document.querySelector('#gpt').getBoundingClientRect();
      const mini = document.querySelector('#mini').getBoundingClientRect();
      return {
        qT: t('#qT'), quota: t('#qQuota'), route: t('#qRoute'), nn: t('#qNN'),
        gap: t('#qGap'), tasks: t('#qTasks'), note: t('#qNote'),
        canvasInk: ink,
        qtmBox: box ? {x:Math.round(box.x),y:Math.round(box.y),w:Math.round(box.width),h:Math.round(box.height)} : null,
        overlapGpt: box ? !(box.right < gpt.left || box.left > gpt.right || box.bottom < gpt.top || box.top > gpt.bottom) : null,
        overlapMini: box ? !(box.right < mini.left || box.left > mini.right || box.bottom < mini.top || box.top > mini.bottom) : null,
        errs: (window.__jsErrors||[]).slice(-4)
      };
    }""")
    print(json.dumps(info, ensure_ascii=False, indent=1))
    print("console errors:", errs[:6])
    cdp = pg.context.new_cdp_session(pg)
    shot = cdp.send("Page.captureScreenshot", {"format": "png"})
    import base64
    with open(OUT, "wb") as f:
        f.write(base64.b64decode(shot["data"]))
    box = info.get("qtmBox")
    if box:
        clip = {"x": box["x"], "y": box["y"], "width": box["w"], "height": box["h"], "scale": 2}
        shot2 = cdp.send("Page.captureScreenshot", {"format": "png", "clip": clip})
        with open(CROP, "wb") as f:
            f.write(base64.b64decode(shot2["data"]))
    # 点一次「重算路径」验证交互
    pg.click("#qSolve")
    time.sleep(22)
    after = pg.evaluate("() => ({route:(document.querySelector('#qRoute')||{}).textContent, toast:(document.querySelector('#toast')||{}).textContent})")
    print("after solve:", json.dumps(after, ensure_ascii=False))
    b.close()
