# -*- coding: utf-8 -*-
"""深挖 8900 三维视图：nPts / 相机 / 包围盒 / GL 错误"""
import sys, time, json
sys.stdout.reconfigure(encoding="utf-8")
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    br = p.chromium.launch(args=["--no-sandbox", "--use-gl=swiftshader"])
    pg = br.new_page(viewport={"width": 1600, "height": 900})
    errs = []
    pg.on("console", lambda m: errs.append(m.type + ":" + m.text[:120]) if m.type in ("error", "warning") else None)
    pg.goto("http://127.0.0.1:8900/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(10)
    out = pg.evaluate("""() => {
      const o = {};
      o.nPts = (typeof nPts!=='undefined') ? nPts : 'undef';
      o.seq  = (typeof S!=='undefined') ? S.seq : 'undef';
      o.dist = S ? S.dist : null; o.yaw = S?S.yaw:null; o.pitch = S?S.pitch:null;
      o.follow = S?S.follow:null; o.target = S?S.target:null; o.pose = S?S.pose:null;
      o.diag = window.__cloudDiag || null;
      o.fps = S?S.fps:null;
      o.canvas = [canvas.width, canvas.height];
      o.gl = gl ? 'ok' : 'null';
      // 包围盒
      if (typeof posArr!=='undefined' && typeof nPts!=='undefined' && nPts>0) {
        let mn=[1e9,1e9,1e9], mx=[-1e9,-1e9,-1e9];
        for (let i=0;i<nPts;i++){for(let k=0;k<3;k++){const v=posArr[i*3+k];
          if(v<mn[k])mn[k]=v; if(v>mx[k])mx[k]=v;}}
        o.bbox = {min: mn.map(v=>+v.toFixed(2)), max: mx.map(v=>+v.toFixed(2))};
        // 颜色统计
        let dark=0, bright=0;
        for (let i=0;i<Math.min(nPts,3000);i++){const s=colArr[i*3]+colArr[i*3+1]+colArr[i*3+2];
          if(s<120)dark++; else bright++;}
        o.colDark = dark; o.colBright = bright;
      }
      return o;
    }""")
    print(json.dumps(out, ensure_ascii=False, indent=1))
    print("CONSOLE:", errs[:8])
    br.close()
