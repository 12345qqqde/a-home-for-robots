import io
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""setInterval(pollState, 500);""",
"""// 浏览器自诊断回传（headless 无法看 console 时用）
setInterval(() => {
  try {
    fetch("/api/diag", { method: "POST", body: JSON.stringify({
      pts: nPts, seq: S.seq, glLog: (window.__glLog || []).slice(-6),
      jsErr: window.__jsErrors || [], cloud: window.__cloudDiag,
      title: document.title, camLoaded: $("imgL").naturalWidth,
      depthLoaded: $("imgD").naturalWidth, t: Date.now()
    })}).catch(() => {});
  } catch (e) {}
}, 1500);
setInterval(pollState, 500);""")
io.open(h, "w", encoding="utf-8").write(t)

p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("""TWIN = None""", """TWIN = None
DIAG = {"payload": None}""")
s = s.replace("""            if p == "/api/health":
                return self._send(json.dumps({"ok": True, "points": len(TWIN.points)}))""",
"""            if p == "/api/health":
                return self._send(json.dumps({"ok": True, "points": len(TWIN.points)}))
            if p == "/api/diag":
                return self._send(json.dumps(DIAG.get("payload"), ensure_ascii=False))""")
s = s.replace("""            if self.path == "/api/reset":""",
"""            if self.path == "/api/diag":
                DIAG["payload"] = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 2)) or b"{}")
                return self._send("{}")
            if self.path == "/api/reset":""")
io.open(p, "w", encoding="utf-8").write(s)
print("diag endpoint added")
