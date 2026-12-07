# -*- coding: utf-8 -*-
"""验收融合后的 :8900 大屏：3D 点云是否真的按时间在删、新面板是否渲染、有无 JS 报错。"""
import json, time, sys
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8900/"
OUT = r"D:\视觉抓取\fuse_8900.png"

PROBE = """() => {
  const g = (id) => { const e = document.getElementById(id); return e ? e.textContent.trim() : null; };
  const img = document.getElementById('occImg');
  return {
    nPts: window.nPts !== undefined ? window.nPts : null,
    slotSize: (typeof slotOf !== 'undefined') ? slotOf.size : null,
    goneSeq: (typeof goneSeq !== 'undefined') ? goneSeq : null,
    nGone: (typeof nGone !== 'undefined') ? nGone : null,
    hPts: g('hPts'), hGone: g('hGone'),
    occT: g('occT'), occMeta: g('occMeta'),
    occImgOk: !!(img && img.naturalWidth > 0),
    occImgW: img ? img.naturalWidth : 0,
    mState: g('mState'), mStep: g('mStep'), mGap: g('mGap'), mAge: g('mAge'),
    mLogN: document.querySelectorAll('#mLog div').length,
    hasOcc: !!document.getElementById('occ'),
    hasMission: !!document.getElementById('mission'),
    jsErr: (window.__jsErrors || []).slice(-5),
    glLog: (window.__glLog || []).slice(-5),
    cloudDiag: window.__cloudDiag,
  };
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
    pg = b.new_page(viewport={"width": 1600, "height": 950})
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.on("pageerror", lambda e: errs.append("PAGEERROR " + str(e)))
    pg.goto(URL, wait_until="load", timeout=45000)
    pg.wait_for_timeout(6000)
    a = pg.evaluate(PROBE)
    print("T+6s ", json.dumps(a, ensure_ascii=False))
    pg.wait_for_timeout(9000)
    c = pg.evaluate(PROBE)
    print("T+15s", json.dumps(c, ensure_ascii=False))
    pg.screenshot(path=OUT, full_page=False)
    print("\nconsole errors:", errs[:6])
    ok = True
    if not a["hasOcc"] or not a["hasMission"]:
        print("FAIL 新面板缺失"); ok = False
    if not c["occImgOk"]:
        print("FAIL 占用栅格图没加载"); ok = False
    if a["hGone"] is None:
        print("FAIL 顶栏衰减统计缺失"); ok = False
    ga = int((a["hGone"] or "0").replace(",", ""))
    gc = int((c["hGone"] or "0").replace(",", ""))
    print("衰减计数 %d -> %d  (增长 %d)" % (ga, gc, gc - ga))
    if gc <= ga:
        print("WARN 这段时间没有点被删（可能雷达无数据）")
    if a["nPts"] is not None and c["nPts"] is not None:
        print("GPU 点数 %s -> %s" % (a["nPts"], c["nPts"]))
    if errs:
        print("FAIL 有 JS 报错"); ok = False
    print("\nRESULT", "PASS" if ok else "FAIL")
    print("截图:", OUT)
    b.close()