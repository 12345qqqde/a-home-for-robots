import io
p = r"D:\视觉抓取\inspect\index.html"
s = io.open(p, encoding="utf-8").read()
s = s.replace("""async function pollCloud() {
  try {
    const r = await fetch("/api/cloud?since=" + S.seq, { cache: "no-store" });
    const buf = await r.arrayBuffer();
    if (buf.byteLength < 17) return;""",
"""window.__cloudDiag = "init";
async function pollCloud() {
  try {
    const r = await fetch("/api/cloud?since=" + S.seq, { cache: "no-store" });
    const buf = await r.arrayBuffer();
    window.__cloudDiag = "bytes=" + buf.byteLength + " status=" + r.status;
    if (buf.byteLength < 17) return;""")
s = s.replace("""  } catch (e) { /* ignore */ }
}

let lastImg = 0;""",
"""  } catch (e) { window.__cloudDiag = "ERR " + e; }
}

let lastImg = 0;""")
s = s.replace("""  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length}`;""",
"""  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length} cloud=${window.__cloudDiag} glcode=${gl ? gl.getError() : -1}`;""")
io.open(p, "w", encoding="utf-8").write(s)
print("cloud diag added")
