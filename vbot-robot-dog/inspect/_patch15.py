import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()
if '"fps": round(self.fps' not in s:
    s = s.replace('"latency_ms": round(self.latency * 1000, 1),',
                  '"latency_ms": round(self.latency * 1000, 1),\n                "fps": round(self.fps, 2),\n                "nsamples": self.nsamples,')
io.open(p, "w", encoding="utf-8").write(s)
print("snapshot patched")
