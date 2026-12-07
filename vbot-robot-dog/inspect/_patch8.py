import io
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""let lastT = 0;
function frame(t) {""",
"""window.__glLog = [];
function chk(tag) { const e = gl.getError(); if (e !== gl.NO_ERROR) { window.__glLog.push(tag + ":" + e); if (window.__glLog.length > 8) window.__glLog.shift(); } }
let lastT = 0;
function frame(t) {""")
t = t.replace("""  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);""",
"""  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); chk("clear");""")
t = t.replace("""  gl.drawArrays(gl.LINES, 0, GRID_N);""", """  gl.drawArrays(gl.LINES, 0, GRID_N); chk("grid");""")
t = t.replace("""    gl.drawArrays(gl.LINES, 0, dynArr.length / 3);""", """    gl.drawArrays(gl.LINES, 0, Math.floor(dynArr.length / 3)); chk("dyn");""")
t = t.replace("""    gl.drawArrays(gl.POINTS, 0, nPts);""", """    gl.drawArrays(gl.POINTS, 0, nPts); chk("points");""")
t = t.replace("""  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length} cloud=${window.__cloudDiag} glcode=${gl ? gl.getError() : -1}`;""",
"""  document.title = `VBOT巡检 | pts=${nPts} seq=${S.seq} ${glInfo} jsErr=${window.__jsErrors.length} cloud=${window.__cloudDiag} glcode=${gl ? gl.getError() : -1} log=${(window.__glLog || []).slice(-4).join(",")}`;""")
# 去掉重复 drawArrays 的 double-chk：dyn 行已含
io.open(h, "w", encoding="utf-8").write(t)
print("gl instrumentation added")
