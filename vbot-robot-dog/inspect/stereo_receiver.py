#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stereo_receiver.py - 笔记本端接收狗推流，转成本地 MJPEG/单帧接口

两种狗端协议：
  VBS1  JPEG 直推 : u8 ch | u32 len | bytes jpeg
  VBH1  H265 直推 : u8 ch | u32 len | u32 ts_ms | bytes h265

H265 在本机用 PyAV 解码（实测 3.1ms/帧 = 320fps 余量充足）。
狗端只做硬件编码采集，几乎零 CPU —— 这是 30fps 的关键。

接口：
  GET /api/left.mjpg | /api/right.mjpg   MJPEG 流
  GET /api/left.jpg  | /api/right.jpg    最新单帧
  GET /api/health
"""
import argparse
import json
import queue
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAGIC_JPEG = b"VBS1"
MAGIC_H265 = b"VBH1"

LOCK = threading.Lock()
STATE = {
    "left": b"", "right": b"",
    "left_seq": 0, "right_seq": 0,
    "fps_l": 0.0, "fps_r": 0.0, "kbs": 0.0, "raw_fps": 0.0,
    "peer": "", "err": "", "dec_err": "",
    "n": 0, "bytes": 0, "t0": 0.0, "connected": False, "proto": "",
    "_win": {0: [], 1: []},
}
STOP = threading.Event()

# 每通道解码队列（有界，丢旧帧保实时）
Q = {0: queue.Queue(maxsize=8), 1: queue.Queue(maxsize=8)}


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        c = sock.recv(n - len(buf))
        if not c:
            raise ConnectionError("peer closed")
        buf += c
    return buf


def strip_cdr(p):
    """CDR 序列化消息 → 裸 H265 码流（首个起始码起）。"""
    i = p.find(b"\x00\x00\x00\x01")
    if i < 0:
        i = p.find(b"\x00\x00\x01")
    return p[i:] if i >= 0 else None


def push_frame(ch, payload):
    q = Q[ch]
    while True:
        try:
            q.put_nowait(payload)
            return
        except queue.Full:
            try:
                q.get_nowait()   # 丢最旧，保持实时
            except queue.Empty:
                return


def handle_conn(sock, addr):
    with LOCK:
        STATE["peer"] = "%s:%d" % addr
        STATE["connected"] = True
        STATE["err"] = ""
        STATE["t0"] = time.time()
        STATE["n"] = 0
        STATE["bytes"] = 0
    try:
        magic = recv_exact(sock, 4)
        proto = "h265" if magic == MAGIC_H265 else ("jpeg" if magic == MAGIC_JPEG else "?")
        with LOCK:
            STATE["proto"] = proto
        print("[recv] 狗已连接 %s:%d 协议=%s" % (addr[0], addr[1], proto), flush=True)
        if magic not in (MAGIC_JPEG, MAGIC_H265):
            raise ValueError("bad magic %r" % magic)

        while not STOP.is_set():
            if proto == "jpeg":
                ch, ln = struct.unpack(">BI", recv_exact(sock, 5))
                data = recv_exact(sock, ln)
                now = time.time()
                with LOCK:
                    if ch == 0:
                        STATE["left"] = data
                        STATE["left_seq"] += 1
                    else:
                        STATE["right"] = data
                        STATE["right_seq"] += 1
                    STATE["_win"][ch & 1].append(now)
            else:
                ch, ln, _ts = struct.unpack(">BII", recv_exact(sock, 9))
                if ln == 0 or ln > 4_000_000:
                    raise ValueError("bad len %d" % ln)
                data = recv_exact(sock, ln)
                now = time.time()
                push_frame(ch & 1, data)
                with LOCK:
                    w = STATE["_win"][ch & 1]
                    w.append(now)
                    while w and now - w[0] > 2.0:
                        w.pop(0)

            with LOCK:
                STATE["n"] += 1
                STATE["bytes"] += ln + (9 if proto == "h265" else 5)
                el = now - STATE["t0"]
                if el > 1.0:
                    STATE["raw_fps"] = STATE["n"] / el
                    STATE["kbs"] = STATE["bytes"] / el / 1024
                    for c in (0, 1):
                        w = STATE["_win"][c]
                        span = (w[-1] - w[0]) if len(w) > 1 else 0
                        STATE["fps_l" if c == 0 else "fps_r"] = (len(w) - 1) / span if span > 0.2 else 0.0
    except Exception as e:  # noqa: BLE001
        with LOCK:
            STATE["err"] = "%s: %s" % (type(e).__name__, e)
        print("[recv] 连接结束 %s" % STATE["err"], flush=True)
    finally:
        with LOCK:
            STATE["connected"] = False
            STATE["n"] = 0
            STATE["bytes"] = 0
            STATE["t0"] = 0.0
            STATE["_win"] = {0: [], 1: []}
        try:
            sock.close()
        except Exception:  # noqa: BLE001
            pass


def decoder(ch):
    """PyAV 解码 H265 → JPEG，连续解不丢帧。"""
    name = "left" if ch == 0 else "right"
    seq_key = name + "_seq"
    try:
        import av
        import cv2
    except ImportError as e:
        with LOCK:
            STATE["dec_err"] = "缺依赖: %s" % e
        print("[dec] 缺依赖 %s" % e, flush=True)
        return

    ctx = av.CodecContext.create("hevc", "r")
    n_ok = 0
    print("[dec] %s 解码器就绪" % name, flush=True)
    while not STOP.is_set():
        try:
            payload = Q[ch].get(timeout=0.5)
        except queue.Empty:
            continue
        nal = strip_cdr(payload)
        if not nal:
            continue
        try:
            got = False
            for fr in ctx.decode(av.Packet(nal)):
                img = fr.to_ndarray(format="bgr24")
                ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
                if ok:
                    with LOCK:
                        STATE[name] = enc.tobytes()
                        STATE[seq_key] += 1
                        n_ok += 1
                    got = True
            if got:
                with LOCK:
                    STATE["dec_err"] = ""
        except Exception as e:  # noqa: BLE001
            msg = "%s: %s" % (type(e).__name__, str(e)[:60])
            with LOCK:
                if STATE["dec_err"] != msg:
                    STATE["dec_err"] = msg
            try:
                ctx = av.CodecContext.create("hevc", "r")
            except Exception:  # noqa: BLE001
                pass


def accept_loop(port):
    import socket
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(4)
    srv.settimeout(2.0)
    print("[recv] 监听 0.0.0.0:%d（等狗主动连入）" % port, flush=True)
    while not STOP.is_set():
        try:
            c, a = srv.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        threading.Thread(target=handle_conn, args=(c, a), daemon=True).start()
    srv.close()


class H(BaseHTTPRequestHandler):
    server_version = "vbot-recv/2.1"

    def log_message(self, *a):
        pass

    def handle_one_request(self):
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _send(self, code, body, ctype="application/octet-stream"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:  # noqa: BLE001
            pass

    def do_GET(self):  # noqa: N802
        p = self.path.split("?")[0]
        with LOCK:
            L, R = STATE["left"], STATE["right"]
            hp = {"ok": STATE["connected"] and (bool(L) or bool(R)),
                  "fps_l": round(STATE["fps_l"], 1), "fps_r": round(STATE["fps_r"], 1),
                  "raw_fps": round(STATE["raw_fps"], 1), "kbs": round(STATE["kbs"], 1),
                  "n": STATE["n"], "peer": STATE["peer"], "err": STATE["err"],
                  "dec_err": STATE["dec_err"], "proto": STATE["proto"],
                  "connected": STATE["connected"],
                  "left": bool(L), "right": bool(R)}

        if p in ("/api/left.jpg", "/api/right.jpg"):
            b = L if p.endswith("left.jpg") else R
            if not b:
                return self._send(204, b"")
            return self._send(200, b, "image/jpeg")

        if p in ("/api/left.mjpg", "/api/right.mjpg"):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            is_left = p.endswith("left.mjpg")
            last = -1
            try:
                while not STOP.is_set():
                    with LOCK:
                        b = STATE["left"] if is_left else STATE["right"]
                        seq = STATE["left_seq"] if is_left else STATE["right_seq"]
                    if not b or seq == last:
                        time.sleep(0.003)
                        continue
                    last = seq
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(b)).encode() + b"\r\n\r\n")
                    self.wfile.write(b)
                    self.wfile.write(b"\r\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return

        if p == "/api/health":
            return self._send(200, json.dumps(hp).encode(), "application/json")

        if p == "/":
            return self._send(200, (
                "<meta charset=utf-8><title>stereo receiver</title>"
                "<img src=/api/left.mjpg style='width:640px;border:1px solid #333'>"
                "<img src=/api/right.mjpg style='width:320px;border:1px solid #333'>"
                "<h3>狗推流接收器 OK</h3><pre id=o></pre>"
                "<script>setInterval(()=>fetch('/api/health').then(r=>r.json())"
                ".then(j=>o.textContent=JSON.stringify(j,null,1)),1000)</script>"
            ).encode(), "text/html; charset=utf-8")

        self._send(404, b"404")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--listen", type=int, default=9110)
    a = ap.parse_args()
    threading.Thread(target=accept_loop, args=(a.listen,), daemon=True).start()
    threading.Thread(target=decoder, args=(0,), daemon=True).start()
    threading.Thread(target=decoder, args=(1,), daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", a.port), H)
    srv.daemon_threads = True
    print("[recv] HTTP http://0.0.0.0:%d/  推流端口=%d" % (a.port, a.listen), flush=True)
    try:
        srv.serve_forever()
    finally:
        STOP.set()


if __name__ == "__main__":
    main()
