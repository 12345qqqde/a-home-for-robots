# -*- coding: utf-8 -*-
"""前端布局审计：我看不到渲染画面，只能量几何。
列出每个面板的位置/尺寸/层级，找出互相遮挡、超出视口、被压成 0 尺寸的元素。"""
import json
from playwright.sync_api import sync_playwright

PROBE = r"""() => {
  const W = innerWidth, H = innerHeight;
  const out = {viewport:[W,H], items:[], overlaps:[], offscreen:[], zero:[]};
  const els = [...document.querySelectorAll('.panel, canvas, img, #gl, #minimap')];
  const rects = [];
  for (const e of els) {
    const r = e.getBoundingClientRect();
    const cs = getComputedStyle(e);
    const id = e.id || e.className || e.tagName;
    const it = {id:String(id).slice(0,26), tag:e.tagName,
                x:Math.round(r.x), y:Math.round(r.y),
                w:Math.round(r.width), h:Math.round(r.height),
                z:cs.zIndex, disp:cs.display, vis:cs.visibility, op:cs.opacity};
    out.items.push(it);
    if (cs.display==='none'||cs.visibility==='hidden') continue;
    if (r.width<2||r.height<2) { out.zero.push(it.id); continue; }
    if (r.right<0||r.bottom<0||r.x>W||r.y>H) out.offscreen.push(it.id);
    rects.push({id:it.id, r, z:parseInt(cs.zIndex)||0, tag:e.tagName});
  }
  // 面板之间的遮挡（canvas 不算，它本来铺满）
  const pans = rects.filter(o=>o.tag!=='CANVAS');
  for (let i=0;i<pans.length;i++) for (let j=i+1;j<pans.length;j++){
    const a=pans[i].r, b=pans[j].r;
    const ox=Math.min(a.right,b.right)-Math.max(a.left,b.left);
    const oy=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
    if (ox>4&&oy>4) out.overlaps.push([pans[i].id,pans[j].id,Math.round(ox*oy)]);
  }
  // 中央 3D 区域被谁盖住
  const cx=W/2, cy=H/2;
  out.centerCover = pans.filter(o=>cx>=o.r.left&&cx<=o.r.right&&cy>=o.r.top&&cy<=o.r.bottom).map(o=>o.id);
  // 中央 40% 区域的遮挡面积占比
  const bx0=W*0.30,bx1=W*0.70,by0=H*0.25,by1=H*0.75;
  let cov=0;
  for (const o of pans){
    const ox=Math.min(bx1,o.r.right)-Math.max(bx0,o.r.left);
    const oy=Math.min(by1,o.r.bottom)-Math.max(by0,o.r.top);
    if(ox>0&&oy>0) cov+=ox*oy;
  }
  out.centerBlockPct = Math.round(100*cov/((bx1-bx0)*(by1-by0)));
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist"])
    for vw, vh in ((1600, 950), (1366, 768)):
        pg = b.new_page(viewport={"width": vw, "height": vh})
        pg.goto("http://127.0.0.1:8900/", wait_until="load", timeout=45000)
        pg.wait_for_timeout(6000)
        d = pg.evaluate(PROBE)
        print("=" * 70)
        print("视口 %dx%d" % (vw, vh))
        print("  中央被盖住的面板:", d["centerCover"])
        print("  中央 40%% 区域被遮挡: %d%%" % d["centerBlockPct"])
        print("  零尺寸:", d["zero"])
        print("  跑出视口:", d["offscreen"])
        print("  互相遮挡:")
        for a, bb, area in d["overlaps"]:
            print("     %-24s <-> %-24s  %d px²" % (a, bb, area))
        print("  元素清单:")
        for it in d["items"]:
            print("     %-26s %-6s (%5d,%5d) %5dx%-5d z=%-5s %s" %
                  (it["id"], it["tag"], it["x"], it["y"], it["w"], it["h"], it["z"], it["disp"]))
        pg.screenshot(path=r"D:\视觉抓取\layout_%d.png" % vw)
        pg.close()
    b.close()