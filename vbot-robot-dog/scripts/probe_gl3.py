# Render one frame and read pixels in the SAME JS task, so the drawing buffer is still valid
# (readPixels after the frame commits returns a cleared buffer and reports a false "empty").
import json
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8900/"

JS = """() => {
  const o = {};
  const w = canvas.width, h = canvas.height;
  // force one draw synchronously
  try { frame(performance.now()); } catch (e) { o.frameErr = String(e); }
  const px = new Uint8Array(w * h * 4);
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
  let ink = 0;
  for (let i = 0; i < px.length; i += 4) {
    if (px[i] + px[i+1] + px[i+2] > 55) ink++;
  }
  o.ink = ink; o.total = w * h;
  o.nPts = nPts; o.meshNv = (typeof meshNv !== 'undefined') ? meshNv : null;
  o.meshNf = (typeof meshNf !== 'undefined') ? meshNf : null;
  o.viewport = Array.from(gl.getParameter(gl.VIEWPORT));
  o.glErr = gl.getError();
  o.progP = !!progP; o.posBuf = !!posBuf;
  // does the uploaded buffer actually hold our first point?
  try {
    gl.bindBuffer(gl.ARRAY_BUFFER, posBuf);
    const probe = new Float32Array(6);
    gl.getBufferSubData(gl.ARRAY_BUFFER, 0, probe);
    o.bufHead = Array.from(probe).map(v => +v.toFixed(3));
  } catch (e) { o.bufHead = 'err:' + e.message; }
  return o;
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu-sandbox"])
    pg = b.new_page(viewport={"width": 1400, "height": 800})
    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(10000)
    print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1))
    b.close()
