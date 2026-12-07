# Probe deeper WebGL state: canvas size, camera target, and whether pixels are actually drawn.
import json
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8900/"

JS = """() => {
  const o = {};
  o.title = document.title;
  o.canvas = {w: canvas.width, h: canvas.height,
              cw: canvas.clientWidth, ch: canvas.clientHeight};
  o.S = {yaw: S.yaw, pitch: S.pitch, dist: S.dist, follow: S.follow,
         target: S.target, pose: S.pose ? {x:S.pose.x, y:S.pose.y, yaw:S.pose.yaw} : null};
  o.nPts = nPts;
  o.glErr = gl.getError();
  // count non-background pixels in the whole framebuffer
  const w = canvas.width, h = canvas.height;
  const px = new Uint8Array(w * h * 4);
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
  let ink = 0, blue = 0;
  for (let i = 0; i < px.length; i += 4) {
    const r = px[i], g = px[i+1], b = px[i+2];
    if (r + g + b > 60) { ink++; if (b > r + 25) blue++; }
  }
  o.pixels = {ink, blue, total: w * h};
  return o;
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu-sandbox"])
    pg = b.new_page(viewport={"width": 1400, "height": 800})
    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(9000)
    print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1))
    b.close()
