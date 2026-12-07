# Grab a live screenshot of the twin dashboard for visual verification.
# Blocks off-host requests (webfonts/CDNs) so page.screenshot does not hang on "waiting for fonts".
import sys

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8900/"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\视觉抓取\inspect\shot_now.png"
WAIT = int(sys.argv[3]) if len(sys.argv) > 3 else 12000

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-gpu-sandbox"])
    pg = b.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1)
    pg.route("**/*", lambda route: route.abort()
             if not route.request.url.startswith("http://127.0.0.1") else route.continue_())
    pg.goto(URL, wait_until="domcontentloaded", timeout=60000)
    pg.wait_for_timeout(WAIT)
    pg.screenshot(path=OUT, timeout=60000)
    print("saved", OUT)
    print("title", pg.title())
    b.close()
