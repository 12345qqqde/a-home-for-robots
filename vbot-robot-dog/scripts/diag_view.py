# -*- coding: utf-8 -*-
"""诊断 8900 三维视图：点云数组长度 / 相机位置 / 点是否在视锥内"""
import base64, sys, time, json
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8900/"

with sync_playwright() as p:
    br = p.chromium.launch(args=["--no-sandbox"])
    pg = br.new_page(viewport={"width": 1600, "height": 900})
    pg.goto(URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(9)
    info = pg.evaluate("""() => {
      const out = {keys: Object.keys(window).filter(k=>/^(S|cam|CAM|pts|POINTS|trail|T)/.test(k)).slice(0,20)};
      try {
        out.S_seq = (typeof S!=='undefined') ? S.seq : null;
        out.S_cloud = (typeof S!=='undefined' && S.cloud) ? S.cloud.length : null;
      } catch(e){ out.err1 = String(e); }
      // 找 WebGL canvas 与点数量
      const cv = document.querySelector('canvas');
      out.canvas = cv ? [cv.width, cv.height] : null;
      return out;
    }""")
    print("INFO", json.dumps(info, ensure_ascii=False)[:600])
    # 读取页面顶部统计
    stats = pg.evaluate("""() => {
      const t = document.body.innerText.split('\\n').slice(0,3).join(' | ');
      return t;
    }""")
    print("HDR", stats[:200])
    br.close()
