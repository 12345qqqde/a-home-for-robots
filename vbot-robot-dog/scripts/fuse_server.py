# -*- coding: utf-8 -*-
"""把 :8770 的实时能力融合进 :8900 大屏（服务端部分）。
1) 体素点云加时间戳 + 衰减线程 + 删除增量协议 /api/gone
2) /api/mission/* 反向代理到 dog_patrol:8770（避免跨域）
"""
import io, re, sys, py_compile

P = r"D:\视觉抓取\inspect\server.py"
s = io.open(P, encoding="utf-8").read()
orig = s


def sub1(old, new, tag):
    global s
    if old not in s:
        print("MISS", tag)
        sys.exit(1)
    s = s.replace(old, new, 1)
    print("ok  ", tag)


# ---- 1. 常量 ----
sub1("VOXEL = 0.06",
     'VOXEL = 0.06\n'
     '# —— 时间维度：点云不再是永久累积 ——\n'
     'TTL_DYN = float(os.environ.get("TTL_DYN", "6.0"))        # 动态点 6s 没再看到就删\n'
     'TTL_STATIC = float(os.environ.get("TTL_STATIC", "900.0"))  # 静态结构 15min\n'
     'STATIC_SEEN = 12          # 被看到 >=12 次\n'
     'STATIC_SPAN = 20.0        # 且首末观测跨度 >=20s → 判为静态\n'
     'DECAY_GAP = 0.5\n'
     'SELF_R = 0.45             # 狗自身壳/腿的回波，丢弃\n'
     'MISSION = os.environ.get("MISSION", "http://127.0.0.1:8770")',
     "constants")

# ---- 2. __init__ 字段 ----
sub1("        self.stop = threading.Event()",
     '        self.stop = threading.Event()\n'
     '        self.stamp = {}      # voxel -> 最后一次被看到\n'
     '        self.first = {}      # voxel -> 第一次被看到\n'
     '        self.seen = {}       # voxel -> 观测次数\n'
     '        self.gone = []       # [(gseq, [(x,y,z)...])]\n'
     '        self.gseq = 0\n'
     '        self.decayed = 0\n'
     '        self.static_n = 0',
     "init fields")

# ---- 3. 启动衰减线程 ----
sub1('        threading.Thread(target=self.loop_depth, name="depth", daemon=True).start()',
     '        threading.Thread(target=self.loop_depth, name="depth", daemon=True).start()\n'
     '        threading.Thread(target=self.loop_decay, name="decay", daemon=True).start()',
     "decay thread")

# ---- 4. _touch + loop_decay + gone_delta，插在 _add_lidar 之前 ----
sub1("    def _add_lidar(self, lidar):",
     '''    def _touch(self, k, now=None):
        """每次观测都刷时间戳——包括已存在的点，否则静态判定永远不成立。"""
        t = now if now is not None else time.time()
        self.stamp[k] = t
        if k not in self.first:
            self.first[k] = t
        self.seen[k] = self.seen.get(k, 0) + 1

    def _is_static(self, k, ts):
        return (self.seen.get(k, 0) >= STATIC_SEEN
                and (ts - self.first.get(k, ts)) >= STATIC_SPAN)

    def loop_decay(self):
        """按时间删点：动态障碍几秒内消失，静态墙留着。"""
        while True:
            time.sleep(DECAY_GAP)
            try:
                now = time.time()
                with self.lock:
                    dead, dead_pts = [], []
                    nstatic = 0
                    for k, ts in self.stamp.items():
                        age = now - ts
                        if age < TTL_DYN:
                            continue
                        if self._is_static(k, ts):
                            nstatic += 1
                            if age <= TTL_STATIC:
                                continue
                        p = self.points.get(k)
                        if p is not None:
                            dead_pts.append((p[0], p[1], p[2]))
                        dead.append(k)
                    self.static_n = nstatic
                    if dead:
                        for k in dead:
                            self.points.pop(k, None)
                            self.stamp.pop(k, None)
                            self.first.pop(k, None)
                            self.seen.pop(k, None)
                            self.counts.pop(k, None)
                        self.gseq += 1
                        self.gone.append((self.gseq, dead_pts))
                        if len(self.gone) > 64:
                            del self.gone[:-64]
                        self.decayed += len(dead_pts)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.errors.append("decay: %s" % e)
                    self.errors = self.errors[-6:]

    def gone_delta(self, since):
        """返回 (点列表 or None, gseq, need_full)。None+full 表示落后太多，前端整层重取。"""
        with self.lock:
            if since >= self.gseq:
                return [], self.gseq, False
            oldest = self.gone[0][0] if self.gone else self.gseq
            if since + 1 < oldest:
                return None, self.gseq, True
            pts = []
            for gs, ps in self.gone:
                if gs > since:
                    pts.extend(ps)
            return pts, self.gseq, False

    def _add_lidar(self, lidar):''',
     "touch/decay/gone_delta")

# ---- 5. _add_lidar：刷时间戳 + 丢自反射 ----
sub1("""            fwd = float(row[0])
            left = -float(row[1])
            up = float(row[2]) if len(row) > 2 else 0.0""",
     """            if len(row) >= 4 and float(row[3]) < SELF_R:
                continue          # 狗自己的壳/腿
            fwd = float(row[0])
            left = -float(row[1])
            up = float(row[2]) if len(row) > 2 else 0.0""",
     "lidar self-filter")

sub1("""            k = (round(wx / VOXEL) * VOXEL, round(wy / VOXEL) * VOXEL, round(wz / VOXEL) * VOXEL)
            if k not in self.points:
                new[k] = (wx, wy, wz, 90, 190, 255)""",
     """            k = (round(wx / VOXEL) * VOXEL, round(wy / VOXEL) * VOXEL, round(wz / VOXEL) * VOXEL)
            self._touch(k)
            if k not in self.points:
                new[k] = (wx, wy, wz, 90, 190, 255)""",
     "lidar touch")

# ---- 6. _depth_once：刷时间戳 ----
sub1("""                c = self.counts.get(k3, 0) + int(n[i])
                self.counts[k3] = c""",
     """                self._touch(k3)
                c = self.counts.get(k3, 0) + int(n[i])
                self.counts[k3] = c""",
     "depth touch")

# ---- 7. snapshot 增字段 ----
sub1('                "nsamples": self.nsamples, "lidar": self.lidar_n,',
     '                "nsamples": self.nsamples, "lidar": self.lidar_n,\n'
     '                "gone_seq": self.gseq, "decayed": self.decayed,\n'
     '                "static_pts": self.static_n, "ttl_dyn": TTL_DYN,',
     "snapshot fields")

# ---- 8. /api/gone + /api/mission 代理 ----
sub1('            if p == "/api/left.mjpg":',
     '''            if p == "/api/gone":
                q = dict(x.split("=") for x in (u.query or "").split("&") if "=" in x)
                since = int(q.get("since", "0"))
                pts, gseq, full = TWIN.gone_delta(since)
                rows = pts or []
                out = bytearray(struct.pack("<4sIIB3x", b"GONE", gseq, len(rows), 1 if full else 0))
                for r in rows:
                    out += struct.pack("<fff", r[0], r[1], r[2])
                self._send(bytes(out), "application/octet-stream")
                return
            if p.startswith("/api/mission/"):
                tail = p[len("/api/mission"):] + (("?" + u.query) if u.query else "")
                try:
                    with urlopen(MISSION + tail, timeout=8) as r:
                        body = r.read()
                        ct = r.headers.get("Content-Type", "application/json")
                    self._send(body, ct)
                except Exception as e:  # noqa: BLE001
                    self._send(json.dumps({"error": str(e)}), code=502)
                return
            if p == "/api/left.mjpg":''',
     "gone + mission proxy")

# ---- 9. reset 清新字段 ----
sub1("                TWIN.seq = 0; TWIN.yaw_bins.clear(); TWIN.trail.clear()",
     "                TWIN.seq = 0; TWIN.yaw_bins.clear(); TWIN.trail.clear()\n"
     "                TWIN.stamp.clear(); TWIN.first.clear(); TWIN.seen.clear()\n"
     "                TWIN.gone.clear(); TWIN.gseq = 0; TWIN.decayed = 0",
     "reset clears")

# ---- 10. POST 代理 ----
sub1('        if u.path == "/api/reset":',
     '''        if u.path.startswith("/api/mission/"):
            tail = u.path[len("/api/mission"):]
            try:
                req = Request(MISSION + tail, data=body or b"{}",
                              headers={"Content-Type": "application/json"}, method="POST")
                with urlopen(req, timeout=25) as r:
                    self._send(r.read(), r.headers.get("Content-Type", "application/json"))
            except Exception as e:  # noqa: BLE001
                self._send(json.dumps({"error": str(e)}), code=502)
            return
        if u.path == "/api/reset":''',
     "mission POST proxy")

# ---- 11. import ----
m = re.search(r"^from urllib\.request import .*$", s, re.M)
if m:
    line = m.group(0)
    need = [n for n in ("urlopen", "Request") if n not in line]
    if need:
        s = s.replace(line, line + ", " + ", ".join(need), 1)
    print("ok   urllib import:", s[s.index("from urllib.request"):s.index("\n", s.index("from urllib.request"))])
else:
    s = s.replace("import struct", "import struct\nfrom urllib.request import urlopen, Request", 1)
    print("ok   urllib import added")

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
py_compile.compile(P, doraise=True)
print("\nWROTE %d -> %d chars, compile OK" % (len(orig), len(s)))