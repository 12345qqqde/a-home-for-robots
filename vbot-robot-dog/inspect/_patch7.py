import io
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""const gridBuf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
gl.bufferData(gl.ARRAY_BUFFER, buildGrid(), gl.STATIC_DRAW);""",
"""const GRID = buildGrid();
const GRID_N = GRID.length / 3;
const gridBuf = gl.createBuffer();
gl.bindBuffer(gl.ARRAY_BUFFER, gridBuf);
gl.bufferData(gl.ARRAY_BUFFER, GRID, gl.STATIC_DRAW);""")
t = t.replace("""  gl.drawArrays(gl.LINES, 0, 41 * 4 * 2);""", """  gl.drawArrays(gl.LINES, 0, GRID_N);""")
io.open(h, "w", encoding="utf-8").write(t)
print("grid count fixed:", "GRID_N")
