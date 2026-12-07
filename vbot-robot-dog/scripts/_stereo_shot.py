import sys, time, base64
from playwright.sync_api import sync_playwright
OUT = r"D:\视觉抓取\inspect\shot_stereo.png"
with sync_playwright() as p:
    b = p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(8)
    cdp = pg.context.new_cdp_session(pg)
    r = cdp.send("Page.captureScreenshot", {"format": "png"})
    open(OUT, "wb").write(base64.b64decode(r["data"]))
    # 检查双目 img 元素是否真有像素
    info = pg.evaluate("""() => {
      const out = {};
      for (const id of ['imgL','imgR','left','right','camL','camR']) {
        const e = document.getElementById(id);
        if (e) out[id] = {tag:e.tagName, w:e.naturalWidth||e.width, h:e.naturalHeight||e.height, src:(e.src||'').slice(0,40)};
      }
      const imgs = [...document.querySelectorAll('img')].map(e=>({id:e.id,w:e.naturalWidth,h:e.naturalHeight,src:(e.src||'').slice(0,30)}));
      out.all_imgs = imgs;
      return out;
    }""")
    print("IMGS:", info)
    print("SHOT:", OUT)
    b.close()
