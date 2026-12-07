import sys, time, base64, pathlib
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "file:///D:/视觉抓取/percept/quantum_flow.html"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\视觉抓取\percept\shot_qflow.png"

with sync_playwright() as p:
    b = p.chromium.launch(args=["--no-sandbox", "--disable-gpu"])
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(URL, wait_until="networkidle", timeout=30000)
    time.sleep(6)  # 让 8 阶段动画/数据加载
    # CDP 截图，绕开 font-wait 卡死
    cdp = pg.context.new_cdp_session(pg)
    shot = cdp.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})
    pathlib.Path(OUT).write_bytes(base64.b64decode(shot["data"]))
    print("SHOT:", OUT)
    print("pageerrors:", errs[:5])
    # 抓取页面上显示的关键文本
    try:
        txt = pg.evaluate("() => document.body.innerText.slice(0, 800)")
        print("TEXT:", txt.replace("\n", " | ")[:600])
    except Exception as e:
        print("text fail", e)
    b.close()
