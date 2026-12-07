# -*- coding: utf-8 -*-
"""三路 MJPEG 在浏览器里 naturalWidth=0（裂图），但服务端 0.06s 就吐真 JPEG。
分辨：是 MJPEG 解码问题、还是 DOM 搬移导致流被取消、还是 bindCam 的 src 有问题。"""
import json, time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
    pg = b.new_page(viewport={"width": 1366, "height": 768})
    reqs = []
    pg.on("request", lambda r: reqs.append(("REQ", r.url[:80])) if ".mjpg" in r.url or ".jpg" in r.url else None)
    pg.on("response", lambda r: reqs.append(("RES", r.status, r.url[:80])) if ".mjpg" in r.url else None)
    pg.on("requestfailed", lambda r: reqs.append(("FAIL", r.url[:80], str(r.failure)[:50])))
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)

    for wait in (2, 5, 10):
        pg.wait_for_timeout(wait * 1000)
        d = pg.evaluate("""() => [...document.querySelectorAll('img')].map(i=>({
            id:i.id, nw:i.naturalWidth, nh:i.naturalHeight, comp:i.complete,
            src:(i.getAttribute('src')||'').slice(-42),
            inDom:document.body.contains(i),
            parent:i.parentElement.id||i.parentElement.tagName,
            w:Math.round(i.getBoundingClientRect().width)}))""")
        print("t+%ds:" % wait, json.dumps(d, ensure_ascii=False))

    print("\n### mjpg 请求事件:")
    for r in reqs[:20]:
        print("   ", r)

    # 对照实验：同一页里新建一个普通 jpg img 和一个 mjpg img，看谁能解码
    ctl = pg.evaluate("""async () => {
      const mk = (src) => new Promise(res => {
        const im = new Image();
        im.onload = () => res({src:src.slice(-24), ok:true, nw:im.naturalWidth});
        im.onerror = (e) => res({src:src.slice(-24), ok:false, err:'onerror'});
        im.src = src;
        setTimeout(()=>res({src:src.slice(-24), ok:false, nw:im.naturalWidth, timeout:true}), 6000);
      });
      const a = await mk('http://127.0.0.1:8901/api/left.jpg?x=' + Date.now());
      const bb = await mk('http://127.0.0.1:8901/api/left.mjpg?x=' + Date.now());
      return {jpg:a, mjpg:bb};
    }""")
    print("\n### 对照（新建 Image 对象）:", json.dumps(ctl, ensure_ascii=False))
    b.close()