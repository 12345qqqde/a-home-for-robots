import asyncio, json, sys
from playwright.async_api import async_playwright

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1600, "height": 1000})
        errs = []
        pg.on("console", lambda m: errs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        pg.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
        await pg.goto("http://127.0.0.1:8770/", wait_until="load")
        await pg.wait_for_timeout(9000)
        info = await pg.evaluate("""() => {
          const L = document.getElementById('imgL'), R = document.getElementById('imgR');
          const cv = document.getElementById('lidar');
          const ctx = cv.getContext('2d');
          const d = ctx.getImageData(0,0,cv.width,cv.height).data;
          let nonbg = 0;
          for (let i=0;i<d.length;i+=4000) { if (d[i]>20||d[i+1]>25||d[i+2]>30) nonbg++; }
          return {
            leftLoaded: L.complete && L.naturalWidth>0, leftW: L.naturalWidth,
            rightLoaded: R.complete && R.naturalWidth>0, rightW: R.naturalWidth,
            fpsL: document.getElementById('fpsL').textContent,
            fpsR: document.getElementById('fpsR').textContent,
            logCount: document.getElementById('log').children.length,
            logNote: document.getElementById('logNote').textContent,
            sectCount: document.getElementById('sect').children.length,
            door: document.getElementById('doorBox').textContent.slice(0,120),
            pills: [...document.querySelectorAll('.pill')].map(e=>e.textContent),
            canvasPainted: nonbg,
            kv: document.getElementById('kv').textContent.slice(0,200),
            bodyH: document.body.scrollHeight
          };
        }""")
        print("INFO " + json.dumps(info, ensure_ascii=False))
        print("ERRS " + json.dumps(errs[:12], ensure_ascii=False))
        await pg.screenshot(path=r"D:\视觉抓取\dash_check.png", full_page=True)
        await b.close()

asyncio.run(main())