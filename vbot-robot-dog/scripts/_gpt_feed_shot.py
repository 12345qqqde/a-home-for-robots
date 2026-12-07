import sys, time, base64, pathlib
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8900/"
OUT = r"D:\视觉抓取\inspect\shot_gpt_feed.png"

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox", "--disable-gpu"])
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(7)
    # 抓 GPT 卡片文本
    try:
        info = pg.evaluate("""() => {
          const g = document.getElementById('gpt');
          return {
            cap: g.querySelector('.cap').innerText,
            person: document.getElementById('gPerson').textContent,
            gesture: document.getElementById('gGesture').textContent,
            intent: document.getElementById('gIntent').textContent,
            log: document.getElementById('gLog').innerText,
            logCount: document.getElementById('gLog').children.length
          };
        }""")
        print("CAP:", info["cap"])
        print("PERSON:", info["person"], "| GESTURE:", info["gesture"], "| INTENT:", info["intent"])
        print("LOG_COUNT:", info["logCount"])
        print("LOG:\n", info["log"])
    except Exception as e:
        print("eval fail", e)
    # 截 GPT 卡片
    try:
        el = pg.query_selector("#gpt")
        box = el.bounding_box()
        cdp = pg.context.new_cdp_session(pg)
        shot = cdp.send("Page.captureScreenshot", {"format": "png",
            "clip": {"x": box["x"], "y": box["y"], "width": box["width"], "height": box["height"], "scale": 2}})
        pathlib.Path(OUT).write_bytes(base64.b64decode(shot["data"]))
        print("SHOT:", OUT)
    except Exception as e:
        print("shot fail", e)
    print("pageerrors:", errs[:5])
    b.close()
