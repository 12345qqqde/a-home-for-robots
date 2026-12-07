import io
p = r"D:\视觉抓取\inspect\index.html"
s = io.open(p, encoding="utf-8").read()
# 诊断：把关键状态写进 title，便于 --dump-dom / 自动化检查
s = s.replace("<title>VBOT · 实景巡检环境</title>", "<title>VBOT · 实景巡检环境</title>")
s = s.replace("""setInterval(() => { $("clock").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false }); }, 1000);""",
"""window.__jsErrors = [];
window.addEventListener("error", (e) => { window.__jsErrors.push(String(e.message)); });
window.addEventListener("unhandledrejection", (e) => { window.__jsErrors.push("rej:" + String(e.reason)); });
setInterval(() => {
  $("clock").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });
  const glInfo = gl ? (gl.getError() === gl.NO_ERROR ? "gl:ok" : "gl:err") : "gl:none";
  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length}`;
}, 500);""")
io.open(p, "w", encoding="utf-8").write(s)
print("diagnostics added")
