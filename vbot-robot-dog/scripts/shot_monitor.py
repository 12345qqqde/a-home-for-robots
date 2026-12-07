# -*- coding: utf-8 -*-
"""截图 8900 巡检监控页，确认渲染正常（用 CDP 绕过 fonts 卡死）"""
import base64, sys, time
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8900/"
OUT = r"D:\视觉抓取\inspect\shot_monitor_fix.png"

with sync_playwright() as p:
    br = p.chromium.launch(args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1600, "height": 900})
    errs = []
    pg.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append("pageerror:" + str(e)))
    pg.goto(URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(10)
    try:
        cdp = pg.context.new_cdp_session(pg)
        r = cdp.send("Page.captureScreenshot", {"format": "png"})
        open(OUT, "wb").write(base64.b64decode(r["data"]))
        print("SHOT_OK", OUT)
    except Exception as e:
        print("SHOT_ERR", e)
    print("TITLE", pg.title())
    print("ERRS", len(errs))
    for e in errs[:8]:
        print("  ", e[:160])
    br.close()
