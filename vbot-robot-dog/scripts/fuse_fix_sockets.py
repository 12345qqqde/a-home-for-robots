# -*- coding: utf-8 -*-
"""修 ERR_INSUFFICIENT_RESOURCES：Chrome 对同一 host 只有 6 条 HTTP/1.1 连接，
3 条 MJPEG 长连接永久占 3 条，融合后轮询变 7 条 → 必然挤爆。
方案：① 图像流挪到 :8901（独立连接池）② occMeta+mission 合并成一个 /api/fused。
"""
import io, sys, py_compile

S = r"D:\视觉抓取\inspect\server.py"
s = io.open(S, encoding="utf-8").read()


def sub1(txt, old, new, tag):
    if old not in txt:
        print("MISS", tag); sys.exit(1)
    print("ok  ", tag)
    return txt.replace(old, new, 1)


# ---- 合并端点 ----
s = sub1(s, '            if p.startswith("/api/mission/"):',
         '''            if p == "/api/fused":
                out = {}
                for key, tail in (("patrol", "/api/patrol"), ("mapmeta", "/api/mapmeta")):
                    try:
                        with urlopen(MISSION + tail, timeout=6) as r:
                            out[key] = json.loads(r.read())
                    except Exception as e:  # noqa: BLE001
                        out[key] = {"error": str(e)}
                self._send(json.dumps(out, ensure_ascii=False))
                return
            if p.startswith("/api/mission/"):''',
         "fused endpoint")

# ---- 图像专用第二个监听口 ----
s = sub1(s, '    print("[inspect] http://0.0.0.0:%d/  state=%s stream=%s" % (port, DOG, STREAM), flush=True)',
         '''    # 图像流单独一个端口：浏览器对同一 host 只有 6 条连接，
    # 3 条 MJPEG 长连接会把轮询挤死（ERR_INSUFFICIENT_RESOURCES）。
    img_port = port + 1
    try:
        img_srv = ThreadingHTTPServer(("0.0.0.0", img_port), Handler)
        img_srv.daemon_threads = True
        threading.Thread(target=img_srv.serve_forever, daemon=True).start()
        print("[inspect] image stream on :%d" % img_port, flush=True)
    except Exception as e:  # noqa: BLE001
        img_port = port
        print("[inspect] image port fallback %d: %s" % (port, e), flush=True)
    print("[inspect] http://0.0.0.0:%d/  state=%s stream=%s" % (port, DOG, STREAM), flush=True)''',
         "image port")

io.open(S, "w", encoding="utf-8", newline="\n").write(s)
py_compile.compile(S, doraise=True)
print("server compile OK")

# ---------------- HTML ----------------
H = r"D:\视觉抓取\inspect\index.html"
h = io.open(H, encoding="utf-8").read()

h = sub1(h, 'const $ = (id) => document.getElementById(id);',
         '''const $ = (id) => document.getElementById(id);
// 图像走 :8901，和轮询分开连接池
const IMG_BASE = location.protocol + "//" + location.hostname + ":" +
                 ((parseInt(location.port || "8900", 10) || 8900) + 1);''',
         "IMG_BASE")

h = sub1(h, '''    $("imgL").src = "/api/left.jpg?t=" + t;
    $("imgR").src = "/api/right.jpg?t=" + t;
    $("imgD").src = "/api/depth.png?t=" + t;''',
         '''    $("imgL").src = IMG_BASE + "/api/left.jpg?t=" + t;
    $("imgR").src = IMG_BASE + "/api/right.jpg?t=" + t;
    $("imgD").src = IMG_BASE + "/api/depth.png?t=" + t;''',
         "snap imgs")

h = sub1(h, '''    $("imgL").src = "/api/left.mjpg?t=" + t;
    $("imgR").src = "/api/right.mjpg?t=" + t;
    $("imgD").src = "/api/depth.mjpg?t=" + t;''',
         '''    $("imgL").src = IMG_BASE + "/api/left.mjpg?t=" + t;
    $("imgR").src = IMG_BASE + "/api/right.mjpg?t=" + t;
    $("imgD").src = IMG_BASE + "/api/depth.mjpg?t=" + t;''',
         "mjpg imgs")

# 合并 occMeta + mission 为一个请求
h = sub1(h, '''setInterval(pollOccMeta, 1100);
setInterval(pollMission, 900);''',
         '''let fusedBusy = false;
async function pollFused(){
  if (fusedBusy) return;
  fusedBusy = true;
  try {
    const r = await fetch("/api/fused", {cache:"no-store"});
    if (r.ok) {
      const j = await r.json();
      if (j.mapmeta && !j.mapmeta.error) renderOcc(j.mapmeta);
      else $("occT").textContent = "离线";
      if (j.patrol && !j.patrol.error) renderMission(j.patrol);
      else $("mState").textContent = "离线";
    }
  } catch(e){ $("occT").textContent="离线"; $("mState").textContent="离线"; }
  finally { fusedBusy = false; }
}
setInterval(pollFused, 800);''',
         "fused poll")

# 把两个原 poll 拆成纯渲染函数
h = sub1(h, '''async function pollOccMetaInner(){
  try{
    const r = await fetch(MI+"/mapmeta",{cache:"no-store"});
    if(!r.ok) return;
    const m = await r.json();''',
         '''function renderOcc(m){
  try{''',
         "renderOcc head")

h = sub1(h, '''async function pollMissionInner(){
  try{
    const r = await fetch(MI+"/patrol",{cache:"no-store"});
    if(!r.ok) return;
    const j = await r.json();''',
         '''function renderMission(j){
  try{''',
         "renderMission head")

io.open(H, "w", encoding="utf-8", newline="\n").write(h)
print("HTML written", len(h))
for t in ("IMG_BASE", "pollFused", "renderOcc", "renderMission"):
    print("  ", t, t in h)