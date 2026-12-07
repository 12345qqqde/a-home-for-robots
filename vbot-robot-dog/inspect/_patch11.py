import io
p = r"D:\视觉抓取\inspect\server.py"
s = io.open(p, encoding="utf-8").read()

# 缓存最后一帧数据，避免浏览器直接打隧道
s = s.replace("""        self.last_stereo = None   # (L, R, depth) 最近一帧
        self.depth_png = None""",
"""        self.last_stereo = None   # (L, R, depth) 最近一帧
        self.depth_png = None
        self.jpg_l = None
        self.jpg_r = None
        self.state_ts = 0.0""")

s = s.replace("""    def apply_state(self, st):
        with self.lock:
            self.state = st""",
"""    def apply_state(self, st):
        with self.lock:
            self.state = st
            self.state_ts = time.time()""")

s = s.replace("""        except Exception as e:                          # noqa: BLE001
            self.errors.append("stereo: %s" % e)
            self.errors = self.errors[-8:]
            return""",
"""        except Exception as e:                          # noqa: BLE001
            self.errors.append("stereo: %s" % e)
            self.errors = self.errors[-8:]
            return""")

# 保存 JPEG 原始字节
s = s.replace("""        if L is None or R is None:
            return""",
"""        if L is None or R is None:
            return
        with self.lock:
            self.jpg_l = lb
            self.jpg_r = rb""")
s = s.replace("""        try:
            L = cv2.imdecode(np.frombuffer(http_get("/api/left.jpg"), np.uint8), cv2.IMREAD_COLOR)
            R = cv2.imdecode(np.frombuffer(http_get("/api/right.jpg"), np.uint8), cv2.IMREAD_COLOR)""",
"""        try:
            lb = http_get("/api/left.jpg")
            rb = http_get("/api/right.jpg")
            L = cv2.imdecode(np.frombuffer(lb, np.uint8), cv2.IMREAD_COLOR)
            R = cv2.imdecode(np.frombuffer(rb, np.uint8), cv2.IMREAD_COLOR)""")

# 端点改为缓存
s = s.replace("""            if p == "/api/left.jpg":
                return self._send(http_get("/api/left.jpg"), "image/jpeg")
            if p == "/api/right.jpg":
                return self._send(http_get("/api/right.jpg"), "image/jpeg")""",
"""            if p == "/api/left.jpg":
                if not TWIN.jpg_l:
                    return self._send(b"", "image/jpeg", 204)
                return self._send(TWIN.jpg_l, "image/jpeg")
            if p == "/api/right.jpg":
                if not TWIN.jpg_r:
                    return self._send(b"", "image/jpeg", 204)
                return self._send(TWIN.jpg_r, "image/jpeg")""")

# 状态也缓存（浏览器读最新快照，不再每次打隧道）
s = s.replace("""            if p == "/api/state":
                return self._send(json.dumps(TWIN.snapshot(), ensure_ascii=False))""",
"""            if p == "/api/state":
                return self._send(json.dumps(TWIN.snapshot(), ensure_ascii=False))""")

# 采集降到 3 拍一次立体（~1.35s）
s = s.replace("STEREO_EVERY = 2         # 每 N 个 tick 做一次稠密重建",
              "STEREO_EVERY = 3         # 每 N 个 tick 做一次稠密重建")
s = s.replace("TICK = 0.45              # 采集周期 s", "TICK = 0.45              # 采集周期 s")
# 超时加重试上限
s = s.replace('def http_get(path, timeout=6.0):', 'def http_get(path, timeout=4.0):')
io.open(p, "w", encoding="utf-8").write(s)
print("server cache patched")
