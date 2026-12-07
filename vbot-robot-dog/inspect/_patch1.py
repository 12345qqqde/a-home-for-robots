import re, io, sys
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()

# 1) Twin 构造不再阻塞
s = s.replace("""        self.errors = []
        self.run()
""", """        self.errors = []
        self.batches = []      # [(seq, [keys...]), ...] 最近若干批

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
""")

# 2) 记录批次
s = s.replace("""            if new:
                self.seq += 1
                self.pending = new
                self.nsamples += 1
""", """            if new:
                self.seq += 1
                self.pending = new
                self.batches.append((self.seq, new))
                if len(self.batches) > 24:
                    del self.batches[:-24]
                self.nsamples += 1
""")

# 3) delta 支持跨批/全量
s = s.replace("""    def delta(self, since):
        with self.lock:
            keys = self.pending if since < self.seq else []
            rows = [self.points[k] for k in keys if k in self.points]
            return rows, self.seq
""", """    def delta(self, since):
        with self.lock:
            if since >= self.seq:
                return [], self.seq, False
            oldest = self.batches[0][0] if self.batches else self.seq
            if since + 1 < oldest:                       # 客户端太旧 → 全量
                rows = list(self.points.values())
                return rows, self.seq, True
            keys = []
            for sq, ks in self.batches:
                if sq > since:
                    keys.extend(ks)
            rows = [self.points[k] for k in keys if k in self.points]
            return rows, self.seq, False
""")

# 4) 响应头加 full 标志
s = s.replace("""                rows, seq = TWIN.delta(since)
                buf = bytearray(struct.pack("<4sII", b"CLD2", seq, len(rows)))""",
              """                rows, seq, full = TWIN.delta(since)
                buf = bytearray(struct.pack("<4sIIB", b"CLD3", seq, len(rows), 1 if full else 0))""")

# 5) main 里启动线程
s = s.replace("""    TWIN = Twin()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)""",
              """    TWIN = Twin()
    TWIN.start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)""")

io.open(p, "w", encoding="utf-8").write(s)

# 客户端：header 17 字节 + full 语义
h = r"D:\视觉抓取\inspect\index.html"
t = io.open(h, encoding="utf-8").read()
t = t.replace("""    if (buf.byteLength < 12) return;
    const dv = new DataView(buf);
    const seq = dv.getUint32(4, true), cnt = dv.getUint32(8, true);
    if (!cnt) { S.seq = seq; return; }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 12;""",
"""    if (buf.byteLength < 17) return;
    const dv = new DataView(buf);
    const seq = dv.getUint32(4, true), cnt = dv.getUint32(8, true), full = dv.getUint8(12) === 1;
    if (!cnt) { S.seq = seq; return; }
    if (full) { nPts = 0; }
    const add = Math.min(cnt, MAX_PTS - nPts);
    const base = 17;""")
t = t.replace("""    S.seq = seq;
    if (cnt > add) toast("点云已达上限，请清空后继续");""",
"""    S.seq = seq;
    if (cnt > add) toast("点云已达上限，请清空后继续");""")
io.open(h, "w", encoding="utf-8").write(t)
print("patched ok")
