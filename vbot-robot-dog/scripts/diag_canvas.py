# -*- coding: utf-8 -*-
"""只截 3D 画布区域并统计像素，判断点云是否真的画出来了"""
import sys, time, base64, json
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, cv2
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    br = p.chromium.launch(args=["--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader"])
    pg = br.new_page(viewport={"width": 1600, "height": 900})
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(10)
    cdp = pg.context.new_cdp_session(pg)
    shot = cdp.send("Page.captureScreenshot", {"format": "png"})
    raw = base64.b64decode(shot["data"])
    open(r"D:\视觉抓取\inspect\shot_canvas.png", "wb").write(raw)
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    print("full", img.shape)
    # 中心区域 3D 视图（避开左栏与右栏）
    crop = img[120:700, 340:1230]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    nz = int((gray > 40).sum())
    print("crop", crop.shape, "ink>40 =", nz, "ratio=%.3f%%" % (100.0 * nz / gray.size))
    print("mean=%.1f max=%d" % (gray.mean(), gray.max()))
    # 分离蓝色点（点云是蓝/彩色）
    b, g, r = crop[:, :, 0].astype(int), crop[:, :, 1].astype(int), crop[:, :, 2].astype(int)
    bluish = int(((b > 90) & (b > r + 25)).sum())
    print("bluish pixels =", bluish)
    ok, buf = cv2.imencode(".png", crop)          # cv2.imwrite 对中文路径会静默失败
    open(r"D:\视觉抓取\inspect\shot_crop.png", "wb").write(buf.tobytes())
    print("crop saved", ok)
    br.close()
