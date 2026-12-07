import io
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""const locP = { aPos: gl.getAttribLocation(progP, "aPos"), aCol: gl.getAttribLocation(progP, "aCol"), uVP: gl.getUniformLocation(progP, "uVP"), uScale: gl.getUniformLocation(progP, "uScale") };
const locL = { aPos: gl.getAttribLocation(progL, "aPos"), uVP: gl.getUniformLocation(progL, "uVP"), uColor: gl.getUniformLocation(progL, "uColor") };""",
"""const locP = { aPos: gl.getAttribLocation(progP, "aPos"), aCol: gl.getAttribLocation(progP, "aCol"), uVP: gl.getUniformLocation(progP, "uVP"), uScale: gl.getUniformLocation(progP, "uScale") };
const locL = { aPos: gl.getAttribLocation(progL, "aPos"), uVP: gl.getUniformLocation(progL, "uVP"), uColor: gl.getUniformLocation(progL, "uColor") };
window.__progs = {
  pLink: gl.getProgramParameter(progP, gl.LINK_STATUS),
  lLink: gl.getProgramParameter(progL, gl.LINK_STATUS),
  locP: locP, locL: locL,
};""")
t = t.replace("""      title: document.title, camLoaded: $("imgL").naturalWidth,
      depthLoaded: $("imgD").naturalWidth, t: Date.now()""",
"""      title: document.title, camLoaded: $("imgL").naturalWidth,
      depthLoaded: $("imgD").naturalWidth, progs: window.__progs, t: Date.now()""")
io.open(h, "w", encoding="utf-8").write(t)
print("loc diag added")
