# -*- coding: utf-8 -*-
"""轻量截图 + 画布 ink 统计（不依赖 playwright 重启内存压力：用已有 edge/单独 chromium）"""
import sys, time, base64, json, os
sys.stdout.reconfigure(encoding="utf-8")
import numpy as np, cv2
from playwright.sync_api import sync_playwright

OUT = r"D:\视觉抓取\inspect\shot_mesh.png"
with sync_playwright() as p:
    br = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage",
                                 "--use-gl=angle", "--use-angle=swiftshader",
                                 "--disable-gpu-sandbox"])
    pg = br.new_page(viewport={"width": 1600, "height": 900})
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(12)
    diag = pg.evaluate("""() => ({
       nPts: typeof nPts!=='undefined'?nPts:-1,
       meshNv: typeof meshNv!=='undefined'?meshNv:-1,
       meshNf: typeof meshNf!=='undefined'?meshNf:-1,
       meshVer: typeof meshVer!=='undefined'?meshVer:-1,
       meshDiag: window.__meshDiag||null,
       glLog: window.__glLog||[],
       shaderLog: window.__shaderLog||[],
       progs: window.__progs||null,
       jsErr: window.__jsErrors||[],
       yaw: S.yaw, pitch: S.pitch, dist: S.dist,
       pose: S.pose, follow: S.follow, target: S.target
    })""")
    print("DIAG", json.dumps(diag, ensure_ascii=False)[:1400])
    cdp = pg.context.new_cdp_session(pg)
    shot = cdp.send("Page.captureScreenshot", {"format": "png"})
    raw = base64.b64decode(shot["data"])
    open(OUT, "wb").write(raw)
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    crop = img[120:700, 340:1230]
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    nz = int((gray > 40).sum())
    ok, buf = cv2.imencode(".png", crop)
    open(r"D:\视觉抓取\inspect\shot_mesh_crop.png", "wb").write(buf.tobytes())
    print("crop ink ratio %.2f%%  mean %.1f" % (100.0*nz/gray.size, gray.mean()))
    br.close()
