"""验证大屏双目实际刷新帧率：在页面里给 imgL 挂 load 事件计数 3 秒。"""
import sys
import time

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8775/"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\视觉抓取\bigscreen\shot_fps.png"

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu"])
    pg = b.new_page(viewport={"width": 1600, "height": 900})
    pg.goto(URL, wait_until="domcontentloaded", timeout=20000)
    pg.wait_for_timeout(2500)

    pg.evaluate("""() => {
      window.__nL = 0; window.__nR = 0; window.__nD = 0;
      const L = document.getElementById('imgL');
      const R = document.getElementById('imgR');
      const D = document.getElementById('imgD');
      if (L) L.addEventListener('load', () => window.__nL++);
      if (R) R.addEventListener('load', () => window.__nR++);
      if (D) D.addEventListener('load', () => window.__nD++);
    }""")
    t0 = time.time()
    pg.wait_for_timeout(4000)
    el = time.time() - t0
    st = pg.evaluate("() => ({L: window.__nL, R: window.__nR, D: window.__nD, "
                     "sizes: [document.getElementById('imgL').naturalWidth,"
                     " document.getElementById('imgR').naturalWidth]})")
    print("3-4s 内：左目 %d 帧 = %.1f fps，右目 %d 帧 = %.1f fps，深度 %d 帧 = %.1f fps"
          % (st["L"], st["L"] / el, st["R"], st["R"] / el, st["D"], st["D"] / el))
    print("图像原始尺寸:", st["sizes"])

    cdp = pg.context.new_cdp_session(pg)
    shot = cdp.send("Page.captureScreenshot", {"format": "png"})
    import base64
    open(OUT, "wb").write(base64.b64decode(shot["data"]))
    print("截图:", OUT)
    b.close()
