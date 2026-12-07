# Probe the twin page's live WebGL state to explain an empty (or thin) 3D view.
# Reads: how many points are in the VBO, the camera position/target/distance, the point
# size uniform, and the first few actual vertex positions - so we can tell "0 points" from
# "points in the buffer but off-screen / sub-pixel".
import json
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8900/"

JS = """() => {
  const out = {};
  try { out.title = document.title; } catch (e) {}
  try { out.nPts = (typeof nPts !== 'undefined') ? nPts : null; } catch (e) { out.nPts = 'undef'; }
  try { out.MAX_PTS = (typeof MAX_PTS !== 'undefined') ? MAX_PTS : null; } catch (e) {}
  try { out.meshNf = (typeof meshNf !== 'undefined') ? meshNf : null; } catch (e) {}
  try {
    if (typeof cam !== 'undefined' && cam) {
      out.cam = {dist: cam.dist, yaw: cam.yaw, pitch: cam.pitch,
                 target: cam.target, eye: cam.eye};
    }
  } catch (e) { out.cam = 'err:' + e.message; }
  try {
    if (typeof posArr !== 'undefined' && posArr && posArr.length) {
      const s = [];
      for (let i = 0; i < 8; i++) {
        s.push([posArr[i*3].toFixed(3), posArr[i*3+1].toFixed(3), posArr[i*3+2].toFixed(3)]);
      }
      out.firstPts = s;
      out.arrLen = posArr.length;
    }
  } catch (e) { out.firstPts = 'err:' + e.message; }
  try { out.ptSize = (typeof POINT_SIZE !== 'undefined') ? POINT_SIZE : null; } catch (e) {}
  try { out.src = (typeof SRC !== 'undefined') ? SRC : null; } catch (e) {}
  return out;
}"""

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu-sandbox", "--use-gl=angle"])
    pg = b.new_page(viewport={"width": 1400, "height": 800})
    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(9000)
    print(json.dumps(pg.evaluate(JS), ensure_ascii=False, indent=1))
    b.close()
