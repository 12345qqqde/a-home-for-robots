# -*- coding: utf-8 -*-
"""从大屏点云重建三角网格（marching cubes）。
数据源：D:\\视觉抓取 inspect/server.py 的 /api/cloud?since=0 （magic CLD3，每点 15 字节）
输出：/api/mesh 二进制 —— magic MESH + 头 + 顶点/法线/颜色/索引
"""
import os
import sys
import time
import math
import json
import struct
import threading
import collections

import numpy as np
import cv2

# skimage 0.24.0 是本地 vendored（不污染系统 Python），优先从 _py\sk 导入
_SK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_py", "sk")
if os.path.isdir(_SK) and _SK not in sys.path:
    sys.path.insert(0, _SK)
from skimage import measure

sys.stdout.reconfigure(encoding="utf-8")

TWIN = os.environ.get("TWIN", "http://127.0.0.1:8900")
PORT = int(os.environ.get("MESH_PORT", "8912"))
VOX = float(os.environ.get("MESH_VOX", "0.09"))     # 重建栅格
BLUR = float(os.environ.get("MESH_BLUR", "1.15"))   # 高斯平滑（格子数）
LEVEL = float(os.environ.get("MESH_LEVEL", "0.28"))  # 等值面阈值
MIN_PTS = 800
REBUILD_GAP = float(os.environ.get("MESH_GAP", "2.0"))

STATE = {
    "version": 0, "verts": 0, "tris": 0, "pts": 0,
    "ms": 0.0, "ts": 0.0, "err": "", "grid": None, "level": LEVEL,
}
LOCK = threading.Lock()
BLOB = [b""]


def http_get(url, timeout=15):
    import urllib.request
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def parse_cloud(buf):
    """CLD3: magic(4) seq(u32) count(u32) full(u8)+3pad，之后每点 16B = xyz(12B float32) + rgb(3B) + 1B pad"""
    if len(buf) < 16 or buf[:4] != b"CLD3":
        return None
    cnt = struct.unpack_from("<I", buf, 8)[0]
    if cnt == 0:
        return np.zeros((0, 3), np.float32), np.zeros((0, 3), np.uint8)
    rec_size = 16
    if len(buf) >= 16 + cnt * rec_size:
        pass
    elif len(buf) >= 16 + cnt * 15:   # 兼容 15B 紧凑写法
        rec_size = 15
    else:
        cnt = (len(buf) - 16) // 16
        if cnt <= 0:
            return None
    rec = np.frombuffer(buf, dtype=np.uint8, count=cnt * rec_size, offset=16).reshape(cnt, rec_size)
    xyz = rec[:, 0:12].copy().view(np.float32).reshape(cnt, 3).astype(np.float32)
    rgb = rec[:, 12:15].copy()
    ok = np.isfinite(xyz).all(axis=1)
    return xyz[ok], rgb[ok]


def build_mesh(xyz, rgb):
    """占用栅格 → 高斯平滑 → marching cubes → 顶点色"""
    mn = xyz.min(axis=0)
    mx = xyz.max(axis=0)
    pad = VOX * 2
    mn = mn - pad
    mx = mx + pad
    dims = np.maximum(((mx - mn) / VOX).astype(np.int32) + 2, 4)
    # 防止极端情况下爆内存
    while dims[0] * dims[1] * dims[2] > 24000000:
        m = int(np.argmax(dims))
        dims[m] = max(4, dims[m] // 2)
    idx = ((xyz - mn) / VOX).astype(np.int32)
    idx = np.clip(idx, 0, dims - 1)

    field = np.zeros(tuple(dims), np.float32)
    flat = (idx[:, 0] * dims[1] + idx[:, 1]) * dims[2] + idx[:, 2]
    cnts = np.bincount(flat, minlength=int(dims[0] * dims[1] * dims[2]))
    cnts = cnts.reshape(tuple(dims)).astype(np.float32)
    field = (cnts > 0).astype(np.float32)

    # 颜色场：同格平均色
    col = np.zeros(tuple(dims) + (3,), np.float32)
    for c in range(3):
        s = np.bincount(flat, weights=rgb[:, c].astype(np.float32),
                        minlength=cnts.size).reshape(tuple(dims))
        col[:, :, :, c] = s
    nz = np.maximum(cnts, 1)[:, :, :, None]
    col = (col / nz)

    # 平滑：让稀疏点云长出连续表面（scipy 三轴高斯，比手写卷积快两个数量级）
    from scipy.ndimage import gaussian_filter
    field = gaussian_filter(field, sigma=BLUR, mode="constant").astype(np.float32)
    if field.max() <= LEVEL:
        return None, None, None, None, dims

    verts, faces, normals, _ = measure.marching_cubes(
        field, level=LEVEL, spacing=(VOX, VOX, VOX), allow_degenerate=False)
    verts = verts + mn
    # 顶点色：取该顶点所在格的颜色
    vi = np.clip(((verts - mn) / VOX).astype(np.int32), 0, dims - 1)
    vc = col[vi[:, 0], vi[:, 1], vi[:, 2]]
    vc = np.clip(vc, 0, 255).astype(np.uint8)
    # 太黑的格子（没见过点）给个中性灰
    dark = vc.sum(axis=1) < 12
    vc[dark] = (120, 150, 190)
    return verts.astype(np.float32), faces.astype(np.uint32), normals.astype(np.float32), vc, dims


def _blur3d(field, sigma):
    """已由 scipy.ndimage 取代，保留占位以免旧调用报错。"""
    from scipy.ndimage import gaussian_filter
    return gaussian_filter(field, sigma=sigma, mode="constant").astype(np.float32)


def pack_mesh(verts, normals, colors, faces):
    nv = len(verts)
    nf = len(faces)
    head = struct.pack("<4sIIIIf", b"MESH", nv, nf, STATE["version"], int(STATE["pts"]), VOX)
    body = b"".join([
        verts.tobytes(),
        normals.tobytes(),
        colors.tobytes(),
        faces.astype(np.uint32).tobytes(),
    ])
    return head + body


def rebuild():
    t0 = time.time()
    try:
        buf = http_get(TWIN + "/api/cloud?since=0", 20)
        parsed = parse_cloud(buf)
        if parsed is None:
            with LOCK:
                STATE["err"] = "cloud parse failed"
            return
        xyz, rgb = parsed
        if len(xyz) < MIN_PTS:
            with LOCK:
                STATE["pts"] = int(len(xyz))
                STATE["err"] = "too few points"
            return
        out = build_mesh(xyz, rgb)
        verts, faces, normals, colors, dims = out
        if verts is None:
            with LOCK:
                STATE["pts"] = int(len(xyz))
                STATE["err"] = "no iso surface"
                STATE["grid"] = [int(d) for d in dims]
            return
        with LOCK:
            STATE["version"] += 1
            STATE["verts"] = int(len(verts))
            STATE["tris"] = int(len(faces))
            STATE["pts"] = int(len(xyz))
            STATE["ms"] = round((time.time() - t0) * 1000, 1)
            STATE["ts"] = time.time()
            STATE["err"] = ""
            STATE["grid"] = [int(d) for d in dims]
            BLOB[0] = pack_mesh(verts, normals, colors, faces)
    except Exception as e:  # noqa: BLE001
        with LOCK:
            STATE["err"] = "%s: %s" % (type(e).__name__, e)


def loop():
    while True:
        t0 = time.time()
        rebuild()
        dt = REBUILD_GAP - (time.time() - t0)
        if dt > 0:
            time.sleep(dt)


# ---------------- HTTP ----------------
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(200, b"", "text/plain")

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/api/health":
            with LOCK:
                d = dict(STATE)
                d["ok"] = True
                d["blob"] = len(BLOB[0])
                d["backend"] = "skimage marching_cubes"
            self._send(200, json.dumps(d, ensure_ascii=False).encode(), "application/json")
        elif p == "/api/mesh":
            with LOCK:
                blob = BLOB[0]
            if not blob:
                self._send(503, b"", "application/octet-stream")
            else:
                self._send(200, blob, "application/octet-stream")
        elif p == "/":
            self._send(200, b"<h1>mesh api</h1>", "text/html; charset=utf-8")
        else:
            self._send(404, b"", "text/plain")


def main():
    print("[mesh] twin=%s port=%d vox=%.3f level=%.2f" % (TWIN, PORT, VOX, LEVEL), flush=True)
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
