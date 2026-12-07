# -*- coding: utf-8 -*-
"""inspect/server.py - VBOT 实景巡检环境（真机双目 + 激光 + 位姿）v3

数据链路：
    dog:8769  dog_stream.py  MJPEG 左目/右目（~6.5fps，640x480 直推）
    dog:8766  dog_node.py    /api/state（位姿/激光/电量，2s 一次）
    笔记本    SGBM 稠密深度 -> 反投影 -> 6cm 体素融合 -> 浏览器 WebGL

对外（:8900）：
    GET /                 大屏
    GET /api/state        本体状态（缓存）
    GET /api/cloud        点云增量 CLD3
    GET /api/left.mjpg /api/right.mjpg /api/depth.mjpg   MJPEG 实时流
    GET /api/left.jpg /api/right.jpg /api/depth.png      最新单帧
    GET /api/health  /api/diag(POST)
    POST /api/reset
"""
import collections
import json
import math
import os
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen, Request

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
DOG = os.environ.get("DOG", "http://127.0.0.1:8766")           # dog_node 8766（state）
# 必须走 8766 这条**只转发控制口**的隧道：18766 那条同时背着 18767/18768/18769
# 三路 MJPEG，视频把 SSH 连接占满，实测 /api/state 12.5~20s（8766 只要 1.3s）。
STREAM = os.environ.get("STREAM", "http://127.0.0.1:18769")   # dog_stream 8769（MJPEG）

# ---- 相机标定（640x480：原 1920 宽标定 * 480/1920 * 640/480） ----
STEREO_W, STEREO_H = 640, 480
BASE = 0.0695
FX = 788.193359375 * 640.0 / 1920.0
FY = 788.234619140625 * 640.0 / 1920.0
CX = 957.283996582031 * 640.0 / 1920.0
CY = 538.738179688 * 640.0 / 1920.0

# ---- 融合参数 ----
VOXEL = 0.06
# —— 时间维度：点云不再是永久累积 ——
TTL_DYN = float(os.environ.get("TTL_DYN", "6.0"))        # 动态点 6s 没再看到就删
TTL_STATIC = float(os.environ.get("TTL_STATIC", "900.0"))  # 静态结构 15min
STATIC_SEEN = 12          # 被看到 >=12 次
STATIC_SPAN = 20.0        # 且首末观测跨度 >=20s → 判为静态
DECAY_GAP = 0.5
SELF_R = 0.45             # 狗自身壳/腿的回波，丢弃
MISSION = os.environ.get("MISSION", "http://127.0.0.1:8770")
MAX_PTS = 240000
MIN_D = 0.35
MAX_D = 4.2
WZ_MIN, WZ_MAX = -1.4, 2.6        # 世界高度过滤（去掉天花板/天空）
CAM_FWD, CAM_LEFT = 0.098, 0.035  # 相机在机体系的位置
TICK_STATE = 2.0
DEPTH_GAP = 0.18                  # 深度图最长 1/5.5s 更新一次
TURBO = cv2.applyColorMap(np.arange(256, dtype=np.uint8).reshape(-1, 1), cv2.COLORMAP_TURBO).reshape(256, 3)


def http_get(url, timeout=6.0):
    with urlopen(url, timeout=timeout) as r:
        return r.read()


def mjpeg_reader(url, lock, slot, stop):
    """长连接读 MJPEG，持续更新 slot=(jpeg_bytes, ts)。"""
    while not stop.is_set():
        try:
            resp = urlopen(url, timeout=10)
            buf = b""
            while not stop.is_set():
                chunk = resp.read(65536)
                if not chunk:
                    break
                buf += chunk
                while True:
                    i = buf.find(b"--frame")
                    if i < 0:
                        break
                    j = buf.find(b"\r\n\r\n", i)
                    if j < 0:
                        break
                    k = j + 4
                    clen = 0
                    for line in buf[i:j].decode("latin1").split("\r\n"):
                        if line.lower().startswith("content-length:"):
                            clen = int(line.split(":")[1].strip())
                    if clen <= 0:
                        buf = buf[k:]
                        continue
                    end = k + clen
                    if end > len(buf):
                        break
                    jpg = buf[k:end]
                    buf = buf[end:]
                    with lock:
                        slot[0] = jpg
                        slot[1] = time.time()
        except Exception:  # noqa: BLE001
            time.sleep(0.5)


class Twin:
    def __init__(self):
        self.lock = threading.RLock()
        self.points = {}           # voxel -> (x,y,z,r,g,b)
        self.counts = {}
        self.batches = []
        self.seq = 0
        self.t0 = time.time()
        self.latency = 0.0
        self.errors = []
        self.pose = None
        self.posture = "?"
        self.soc = None
        self.lidar_n = 0
        self.trail = []
        self.yaw_bins = set()
        self.img_lock = threading.Lock()
        self.imgL = [b"", 0.0]
        self.imgR = [b"", 0.0]
        self.depth = [b"", 0.0]
        self.nsamples = 0
        self.stamps = collections.deque(maxlen=96)   # 入帧时刻，用于算真实 fps
        self.stop = threading.Event()
        self.stamp = {}      # voxel -> 最后一次被看到
        self.first = {}      # voxel -> 第一次被看到
        self.seen = {}       # voxel -> 观测次数
        self.gone = []       # [(gseq, [(x,y,z)...])]
        self.gseq = 0
        self.decayed = 0
        self.static_n = 0

    # ---------- 线程 ----------
    def start(self):
        threading.Thread(target=self.loop_state, name="state", daemon=True).start()
        threading.Thread(target=mjpeg_reader, args=(STREAM + "/api/left.mjpg", self.img_lock,
                                                    self.imgL, self.stop), name="mjL", daemon=True).start()
        threading.Thread(target=mjpeg_reader, args=(STREAM + "/api/right.mjpg", self.img_lock,
                                                    self.imgR, self.stop), name="mjR", daemon=True).start()
        threading.Thread(target=self.loop_depth, name="depth", daemon=True).start()
        threading.Thread(target=self.loop_decay, name="decay", daemon=True).start()

    def loop_state(self):
        while True:
            t0 = time.time()
            try:
                j = json.loads(http_get(DOG + "/api/state", 20))
                with self.lock:
                    pose = j.get("pose") or {}
                    loco = j.get("locomotion") or {}
                    bms = j.get("bms") or {}
                    lidar = j.get("lidar") or []
                    self.latency = time.time() - t0
                    if pose:
                        self.pose = {"x": float(pose.get("x", 0)), "y": float(pose.get("y", 0)),
                                     "yaw": float(pose.get("yaw", 0))}
                        self._trail(pose)
                    self.posture = loco.get("posture") or self.posture
                    self.soc = bms.get("soc")
                    self.lidar_n = len(lidar)
                    if lidar:
                        self._add_lidar(lidar)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.errors.append("%s: %s" % (time.strftime("%H:%M:%S"), e))
                    self.errors = self.errors[-6:]
            dt = TICK_STATE - (time.time() - t0)
            if dt > 0:
                time.sleep(dt)

    def loop_depth(self):
        last = 0.0
        while True:
            time.sleep(0.04)
            if time.time() - last < DEPTH_GAP:
                continue
            with self.img_lock:
                L, tl = self.imgL
                R, tr = self.imgR
            if not L or not R or abs(tl - tr) > 0.6:
                continue
            last = time.time()
            try:
                self._depth_once(L, R)
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.errors.append("depth: %s" % e)
                    self.errors = self.errors[-6:]

    # ---------- 融合 ----------
    def _trail(self, pose):
        x, y = float(pose.get("x", 0)), float(pose.get("y", 0))
        if not self.trail or math.hypot(x - self.trail[-1][0], y - self.trail[-1][1]) > 0.25:
            self.trail.append([round(x, 3), round(y, 3)])
            self.trail = self.trail[-300:]
        yaw = float(pose.get("yaw", 0))
        self.yaw_bins.add(int(((yaw + math.pi) / (2 * math.pi)) * 12) % 12)

    def _touch(self, k, now=None):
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

    def _add_lidar(self, lidar):
        p = self.pose
        if not p:
            return
        cy, sy = math.cos(p["yaw"]), math.sin(p["yaw"])
        new = {}
        for row in lidar:
            if not isinstance(row, (list, tuple)) or len(row) < 2:
                continue
            if len(row) >= 4 and float(row[3]) < SELF_R:
                continue          # 狗自己的壳/腿
            fwd = float(row[0])
            left = -float(row[1])
            up = float(row[2]) if len(row) > 2 else 0.0
            wx = p["x"] + fwd * cy - left * sy
            wy = p["y"] + fwd * sy + left * cy
            wz = up + 0.30
            k = (round(wx / VOXEL) * VOXEL, round(wy / VOXEL) * VOXEL, round(wz / VOXEL) * VOXEL)
            self._touch(k)
            if k not in self.points:
                new[k] = (wx, wy, wz, 90, 190, 255)
        if new:
            self._commit(new)

    def _depth_once(self, Lb, Rb):
        L = cv2.imdecode(np.frombuffer(Lb, np.uint8), cv2.IMREAD_COLOR)
        R = cv2.imdecode(np.frombuffer(Rb, np.uint8), cv2.IMREAD_COLOR)
        if L is None or R is None:
            return
        if L.shape[1] != STEREO_W or L.shape[0] != STEREO_H:
            L = cv2.resize(L, (STEREO_W, STEREO_H))
            R = cv2.resize(R, (STEREO_W, STEREO_H))
        gl = cv2.cvtColor(L, cv2.COLOR_BGR2GRAY)
        gr = cv2.cvtColor(R, cv2.COLOR_BGR2GRAY)
        m = cv2.StereoSGBM_create(minDisparity=1, numDisparities=64, blockSize=5,
                                  P1=8 * 25, P2=32 * 25, disp12MaxDiff=1,
                                  uniquenessRatio=10, speckleWindowSize=60, speckleRange=2,
                                  mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
        disp = m.compute(gl, gr).astype(np.float32) / 16.0
        z = np.zeros_like(disp)
        np.divide(FX * BASE, disp, out=z, where=disp > 1.0)
        # 深度伪彩
        zn = np.clip(z / MAX_D, 0, 1)
        zimg = (TURBO[(zn * 255).astype(np.uint8)][:, :, 0] * (z > MIN_D)).astype(np.uint8)
        ok, png = cv2.imencode(".png", zimg)
        if ok:
            with self.img_lock:
                self.depth = [png.tobytes(), time.time()]
        # 反投影
        ys, xs = np.nonzero((z > MIN_D) & (z < MAX_D))
        if len(xs) == 0:
            return
        stride = max(1, int(math.sqrt(len(xs) / 26000)))
        ys, xs = ys[::stride], xs[::stride]
        zz = z[ys, xs]
        X = (xs.astype(np.float32) - CX) * zz / FX
        Y = (ys.astype(np.float32) - CY) * zz / FY
        fwd = zz + CAM_FWD
        left = -X + CAM_LEFT
        up = -Y
        p = self.pose
        if p:
            cy, sy = math.cos(p["yaw"]), math.sin(p["yaw"])
            wx = p["x"] + fwd * cy - left * sy
            wy = p["y"] + fwd * sy + left * cy
        else:
            wx, wy = fwd, left
        wz = up + 0.30
        keep = (wz > WZ_MIN) & (wz < WZ_MAX)
        if not keep.any():
            return
        wx, wy, wz = wx[keep].astype(np.float32), wy[keep].astype(np.float32), wz[keep].astype(np.float32)
        ys2, xs2 = ys[keep], xs[keep]
        B = L[ys2, xs2, 0].astype(np.float32)
        G = L[ys2, xs2, 1].astype(np.float32)
        Rc = L[ys2, xs2, 2].astype(np.float32)

        # 体素：numpy 分组聚合（快），每条唯一体素只做一次字典操作
        kx = np.round(wx / VOXEL).astype(np.int64)
        ky = np.round(wy / VOXEL).astype(np.int64)
        kz = np.round(wz / VOXEL).astype(np.int64)
        code = (kx + 400000) * 800000000 + (ky + 400000) * 8000 + (kz + 400)
        uniq, inv = np.unique(code, return_inverse=True)
        inv = inv.ravel()
        n = np.bincount(inv, minlength=len(uniq)).astype(np.float32)
        mx = (np.bincount(inv, weights=wx, minlength=len(uniq)) / n).astype(np.float32)
        my = (np.bincount(inv, weights=wy, minlength=len(uniq)) / n).astype(np.float32)
        mz = (np.bincount(inv, weights=wz, minlength=len(uniq)) / n).astype(np.float32)
        mb = (np.bincount(inv, weights=B, minlength=len(uniq)) / n).astype(np.int32)
        mg = (np.bincount(inv, weights=G, minlength=len(uniq)) / n).astype(np.int32)
        mr = (np.bincount(inv, weights=Rc, minlength=len(uniq)) / n).astype(np.int32)
        new = {}
        with self.lock:
            for i in range(len(uniq)):
                k3 = (round(float(mx[i]) / VOXEL) * VOXEL,
                      round(float(my[i]) / VOXEL) * VOXEL,
                      round(float(mz[i]) / VOXEL) * VOXEL)
                self._touch(k3)
                c = self.counts.get(k3, 0) + int(n[i])
                self.counts[k3] = c
                if c >= 2 and k3 not in self.points:
                    new[k3] = (float(mx[i]), float(my[i]), float(mz[i]),
                               int(mb[i]), int(mg[i]), int(mr[i]))
                if len(self.points) + len(new) > MAX_PTS:
                    break
        if new:
            self._commit(new)

    def _commit(self, new):
        with self.lock:
            for k, v in new.items():
                if k not in self.points:
                    self.points[k] = v
            self.seq += 1
            self.batches.append((self.seq, list(new.keys())))
            if len(self.batches) > 32:
                del self.batches[:-32]
            self.nsamples += 1
            self.stamps.append(time.time())

    def fps(self):
        """近 5 秒真实入帧率：前端顶栏「帧率」读的就是这个，之前根本没发过。"""
        now = time.time()
        recent = [t for t in self.stamps if now - t <= 5.0]
        if len(recent) < 2:
            return 0.0
        span = recent[-1] - recent[0]
        return round((len(recent) - 1) / span, 2) if span > 0.05 else 0.0

    # ---------- 前端接口 ----------
    def snapshot(self):
        with self.lock:
            return {
                "pose": self.pose, "posture": self.posture, "soc": self.soc,
                "points": len(self.points), "seq": self.seq,
                "trail": self.trail[-300:],
                "yaw_pct": round(len(self.yaw_bins) / 12 * 100, 1),
                "latency_ms": round(self.latency * 1000, 1),
                "fps": self.fps(),
                "nsamples": self.nsamples, "lidar": self.lidar_n,
                "gone_seq": self.gseq, "decayed": self.decayed,
                "static_pts": self.static_n, "ttl_dyn": TTL_DYN,
                "errors": self.errors[-3:], "t": round(time.time() - self.t0, 1),
            }

    def delta(self, since):
        with self.lock:
            if since >= self.seq:
                return [], self.seq, False
            oldest = self.batches[0][0] if self.batches else self.seq
            if since + 1 < oldest:
                return list(self.points.values()), self.seq, True
            keys = []
            for sq, ks in self.batches:
                if sq > since:
                    keys.extend(ks)
            rows = [self.points[k] for k in keys if k in self.points]
            return rows, self.seq, False


TWIN = None
DIAG = {"payload": None}


class Handler(BaseHTTPRequestHandler):
    server_version = "vbot-inspect/3.0"

    def handle_one_request(self):
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def log_message(self, *a):
        pass

    def _send(self, body, ctype="application/json; charset=utf-8", code=200):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _mjpg(self, name):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        last = None
        try:
            while True:
                with TWIN.img_lock:
                    slot = getattr(TWIN, name)
                    b, ts = slot[0], slot[1]
                if not b or ts == last:
                    time.sleep(0.02)
                    continue
                last = ts
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                 + str(len(b)).encode() + b"\r\n\r\n")
                self.wfile.write(b)
                self.wfile.write(b"\r\n")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        p = u.path
        try:
            if p in ("/", "/index.html"):
                self._send((HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
                return
            if p == "/api/state":
                self._send(json.dumps(TWIN.snapshot()))
                return
            if p == "/api/cloud":
                q = dict(x.split("=") for x in (u.query or "").split("&") if "=" in x)
                since = int(q.get("since", "0"))
                rows, seq, full = TWIN.delta(since)
                out = bytearray(struct.pack("<4sIIB3x", b"CLD3", seq, len(rows), 1 if full else 0))
                for r in rows:
                    out += struct.pack("<fffBBBB", r[0], r[1], r[2], r[3], r[4], r[5], 0)
                self._send(bytes(out), "application/octet-stream")
                return
            if p == "/api/gone":
                q = dict(x.split("=") for x in (u.query or "").split("&") if "=" in x)
                since = int(q.get("since", "0"))
                pts, gseq, full = TWIN.gone_delta(since)
                rows = pts or []
                out = bytearray(struct.pack("<4sIIB3x", b"GONE", gseq, len(rows), 1 if full else 0))
                for r in rows:
                    out += struct.pack("<fff", r[0], r[1], r[2])
                self._send(bytes(out), "application/octet-stream")
                return
            if p == "/api/fused":
                out = {}
                for key, tail in (("patrol", "/api/patrol"), ("mapmeta", "/api/mapmeta")):
                    try:
                        with urlopen(MISSION + tail, timeout=6) as r:
                            out[key] = json.loads(r.read())
                    except Exception as e:  # noqa: BLE001
                        out[key] = {"error": str(e)}
                self._send(json.dumps(out, ensure_ascii=False))
                return
            if p.startswith("/api/mission/"):
                tail = "/api" + p[len("/api/mission"):] + (("?" + u.query) if u.query else "")
                try:
                    with urlopen(MISSION + tail, timeout=8) as r:
                        body = r.read()
                        ct = r.headers.get("Content-Type", "application/json")
                    self._send(body, ct)
                except Exception as e:  # noqa: BLE001
                    self._send(json.dumps({"error": str(e)}), code=502)
                return
            if p == "/api/left.mjpg":
                self._mjpg("imgL"); return
            if p == "/api/right.mjpg":
                self._mjpg("imgR"); return
            if p == "/api/depth.mjpg":
                self._mjpg("depth"); return
            if p in ("/api/left.jpg", "/api/right.jpg", "/api/depth.png"):
                with TWIN.img_lock:
                    b, ts = (TWIN.imgL if p == "/api/left.jpg" else
                             TWIN.imgR if p == "/api/right.jpg" else TWIN.depth)
                if not b:
                    self._send(b"", code=204)
                    return
                self._send(b, "image/png" if p.endswith(".png") else "image/jpeg")
                return
            if p == "/api/health":
                self._send(json.dumps({"ok": True, "t": round(time.time() - TWIN.t0, 1),
                                       "points": len(TWIN.points)}))
                return
            if p == "/api/diag":
                self._send(json.dumps(DIAG.get("payload")))
                return
            self._send(b"404", code=404)
        except Exception as e:  # noqa: BLE001
            self._send(("err: %s" % e).encode(), code=500)

    def do_POST(self):  # noqa: N802
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        if u.path == "/api/diag":
            try:
                DIAG["payload"] = json.loads(body or b"{}")
            except Exception:  # noqa: BLE001
                pass
            self._send(b'{"ok":true}')
            return
        if u.path.startswith("/api/mission/"):
            tail = "/api" + u.path[len("/api/mission"):]
            try:
                req = Request(MISSION + tail, data=body or b"{}",
                              headers={"Content-Type": "application/json"}, method="POST")
                with urlopen(req, timeout=25) as r:
                    self._send(r.read(), r.headers.get("Content-Type", "application/json"))
            except Exception as e:  # noqa: BLE001
                self._send(json.dumps({"error": str(e)}), code=502)
            return
        if u.path == "/api/reset":
            with TWIN.lock:
                TWIN.points.clear(); TWIN.counts.clear(); TWIN.batches.clear()
                TWIN.seq = 0; TWIN.yaw_bins.clear(); TWIN.trail.clear()
                TWIN.stamp.clear(); TWIN.first.clear(); TWIN.seen.clear()
                TWIN.gone.clear(); TWIN.gseq = 0; TWIN.decayed = 0
            self._send(b'{"ok":true}')
            return
        self._send(b"404", code=404)


def main():
    global TWIN
    cv2.setNumThreads(2)
    TWIN = Twin()
    TWIN.start()
    port = int(os.environ.get("PORT", "8900"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    # 图像流单独一个端口：浏览器对同一 host 只有 6 条连接，
    # 3 条 MJPEG 长连接会把轮询挤死（ERR_INSUFFICIENT_RESOURCES）。
    img_port = port + 1
    try:
        img_srv = ThreadingHTTPServer(("0.0.0.0", img_port), Handler)
        img_srv.daemon_threads = True
        threading.Thread(target=img_srv.serve_forever, daemon=True).start()
        print("[inspect] image stream on :%d" % img_port, flush=True)
    except Exception as e:  # noqa: BLE001
        img_port = port
        print("[inspect] image port fallback %d: %s" % (port, e), flush=True)
    print("[inspect] http://0.0.0.0:%d/  state=%s stream=%s" % (port, DOG, STREAM), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
