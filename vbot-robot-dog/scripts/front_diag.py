# -*- coding: utf-8 -*-
"""前端真实加载诊断：服务端已确认发的是修好的 HTML（rail_css/rails_js 都在），
所以要么浏览器缓存旧版，要么 rails() 在运行时抛异常。这里抓 console 错误 + 实际布局。"""
import json
from playwright.sync_api import sync_playwright

PROBE = r"""() => {
  const W=innerWidth,H=innerHeight;
  const rails=[...document.querySelectorAll('.rail')].map(r=>({
    id:r.id, kids:[...r.children].map(c=>c.id),
    rect:(()=>{const b=r.getBoundingClientRect();return [Math.round(b.x),Math.round(b.y),Math.round(b.width),Math.round(b.height)];})()
  }));
  const pans=[...document.querySelectorAll('.panel')].map(e=>{
    const b=e.getBoundingClientRect(), cs=getComputedStyle(e);
    return {id:e.id, parent:e.parentElement.id||e.parentElement.tagName,
            pos:cs.position, x:Math.round(b.x),y:Math.round(b.y),
            w:Math.round(b.width),h:Math.round(b.height)};
  });
  const imgs=[...document.querySelectorAll('img')].map(i=>({
    id:i.id, src:i.getAttribute('src'), cur:(i.currentSrc||'').slice(0,60),
    ok:i.complete&&i.naturalWidth>0, nw:i.naturalWidth, nh:i.naturalHeight}));
  let gl=false, glErr='';
  try{const c=document.createElement('canvas');
      gl=!!(c.getContext('webgl2')||c.getContext('webgl'));}catch(e){glErr=String(e);}
  const txt=document.body.innerText;
  return {rails, pans, imgs, gl, glErr,
    webglWarn: txt.includes('不支持 WebGL'),
    topbar: (document.getElementById('hud')||document.body).innerText.slice(0,200),
    hasPipeline: typeof pipeline==='function',
    pipeStopped: (typeof pipeStopped!=='undefined')?pipeStopped:'undef',
    nPts: (typeof nPts!=='undefined')?nPts:'undef'};
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
    pg = b.new_page(viewport={"width": 1366, "height": 768})
    errs, fails = [], []
    pg.on("console", lambda m: errs.append(m.type + ": " + m.text[:200]) if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append("PAGEERROR: " + str(e)[:300]))
    pg.on("requestfailed", lambda r: fails.append(r.url[:90] + " :: " + str(r.failure)[:60]))
    # MJPEG 是永不结束的下载，load 事件永远不触发 —— 必须用 domcontentloaded
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)
    pg.wait_for_timeout(7000)
    d = pg.evaluate(PROBE)
    print("### console/page errors:", json.dumps(errs[:12], ensure_ascii=False, indent=1))
    print("### failed requests:", json.dumps(fails[:12], ensure_ascii=False, indent=1))
    print("### WebGL:", d["gl"], d["glErr"], " 页面显示不支持WebGL:", d["webglWarn"])
    print("### pipeline fn:", d["hasPipeline"], " stopped:", d["pipeStopped"], " nPts:", d["nPts"])
    print("### rails:", json.dumps(d["rails"], ensure_ascii=False))
    print("### panels:")
    for x in d["pans"]:
        print("   %-10s parent=%-8s %-8s (%4d,%4d) %4dx%-4d" % (x["id"], x["parent"], x["pos"], x["x"], x["y"], x["w"], x["h"]))
    print("### images:")
    for x in d["imgs"]:
        print("   %-8s ok=%-5s %sx%s src=%s" % (x["id"], x["ok"], x["nw"], x["nh"], x["src"]))
    print("### topbar text:", repr(d["topbar"][:160]))
    pg.screenshot(path=r"D:\视觉抓取\diag_1366.png")
    b.close()