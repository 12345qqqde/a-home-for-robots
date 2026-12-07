import io
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""function shader(type, src) {
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) console.error(gl.getShaderInfoLog(s));
  return s;
}
function program(vs, fs) {
  const p = gl.createProgram();
  gl.attachShader(p, shader(gl.VERTEX_SHADER, vs)); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) console.error(gl.getProgramInfoLog(p));
  return p;
}""",
"""window.__shaderLog = [];
function shader(type, src, tag) {
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) window.__shaderLog.push(tag + ":" + gl.getShaderInfoLog(s));
  return s;
}
function program(vs, fs, tag) {
  const p = gl.createProgram();
  gl.attachShader(p, shader(gl.VERTEX_SHADER, vs, tag + ".vs")); gl.attachShader(p, shader(gl.FRAGMENT_SHADER, fs, tag + ".fs"));
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) window.__shaderLog.push(tag + ".link:" + gl.getProgramInfoLog(p));
  return p;
}""")
t = t.replace("""const progP = program(VS_POINT, FS_POINT);
const progL = program(VS_LINE, FS_LINE);""",
"""const progP = program(VS_POINT, FS_POINT, "point");
const progL = program(VS_LINE, FS_LINE, "line");""")
t = t.replace("""      progs: window.__progs, t: Date.now()""",
"""      progs: window.__progs, shaderLog: (window.__shaderLog || []).join(" || "), t: Date.now()""")
io.open(h, "w", encoding="utf-8").write(t)

p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("TICK = 0.45              # 采集周期 s", "TICK = 1.0               # 采集周期 s")
s = s.replace("STEREO_EVERY = 3         # 每 N 个 tick 做一次稠密重建", "STEREO_EVERY = 3         # 每 N 个 tick 做一次稠密重建")
s = s.replace("def http_get(path, timeout=4.0):", "def http_get(path, timeout=8.0):")
s = s.replace("""            except Exception as e:                     # noqa: BLE001
                self.errors.append("%s: %s" % (time.strftime("%H:%M:%S"), e))
                self.errors = self.errors[-8:]
                time.sleep(1.0)""",
"""            except Exception as e:                     # noqa: BLE001
                self.errors.append("%s: %s" % (time.strftime("%H:%M:%S"), e))
                self.errors = self.errors[-8:]
                time.sleep(0.8)""")
# 循环结尾停到下一拍
s = s.replace("""                with self.lock:
                    self.fps = 1.0 / max(1e-3, time.time() - t)""",
"""                with self.lock:
                    self.fps = 1.0 / max(1e-3, time.time() - t)
                dt = TICK - (time.time() - t)
                if dt > 0:
                    time.sleep(dt)""")
io.open(p, "w", encoding="utf-8").write(s)
print("patched")
