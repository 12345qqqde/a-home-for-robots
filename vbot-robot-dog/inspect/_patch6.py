import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace('struct.pack("<4sIIB", b"CLD3", seq, len(rows), 1 if full else 0)',
              'struct.pack("<4sIIB3x", b"CLD3", seq, len(rows), 1 if full else 0)')
io.open(p, "w", encoding="utf-8").write(s)

h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""    if (buf.byteLength < 17) return;
    const dv = new DataView(buf);
    const seq = dv.getUint32(4, true), cnt = dv.getUint32(8, true), full = dv.getUint8(12) === 1;
    if (!cnt) { S.seq = seq; return; }
    if (full) { nPts = 0; }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 17;""",
"""    if (buf.byteLength < 16) return;
    const dv = new DataView(buf);
    const seq = dv.getUint32(4, true), cnt = dv.getUint32(8, true), full = dv.getUint8(12) === 1;
    if (!cnt) { S.seq = seq; return; }
    if (full) { nPts = 0; }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 16;""")
# 顶点属性开关：防止跨程序残留导致 INVALID_OPERATION
t = t.replace("""  // 网格
  gl.useProgram(progL);
  gl.uniformMatrix4fv(locL.uVP, false, vp);""",
"""  // 网格
  gl.useProgram(progL);
  if (locP.aCol >= 0) gl.disableVertexAttribArray(locP.aCol);
  gl.enableVertexAttribArray(locL.aPos);
  gl.uniformMatrix4fv(locL.uVP, false, vp);""")
t = t.replace("""  gl.drawArrays(gl.LINES, 0, 41 * 4);""", """  gl.drawArrays(gl.LINES, 0, 41 * 4 * 2);""")
t = t.replace("""  // 点云
  if (nPts > 0) {
    gl.useProgram(progP);
    gl.uniformMatrix4fv(locP.uVP, false, vp);
    gl.uniform1f(locP.uScale, 160 * Math.min(devicePixelRatio || 1, 2));""",
"""  // 点云
  if (nPts > 0) {
    gl.useProgram(progP);
    gl.enableVertexAttribArray(locP.aPos);
    gl.enableVertexAttribArray(locP.aCol);
    gl.uniformMatrix4fv(locP.uVP, false, vp);
    gl.uniform1f(locP.uScale, 160 * Math.min(devicePixelRatio || 1, 2));""")
io.open(h, "w", encoding="utf-8").write(t)
print("client+server protocol patched")
