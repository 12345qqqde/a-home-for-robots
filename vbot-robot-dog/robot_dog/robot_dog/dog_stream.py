#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dog_stream.py - 机器狗实时双目视频流服务（真机 H265 相机 -> JPEG）

与 dog_node.py 解耦：自己用 aorta CLI 高频调用 /get_jpeg_images，
把最新左右目 JPEG 缓存起来，对外提供：
    GET /api/left.mjpg   多部分 MJPEG 实时流
    GET /api/right.mjpg  多部分 MJPEG 实时流
    GET /api/left.jpg    最新单帧
    GET /api/right.jpg   最新单帧
    GET /api/health      采集速率/时间戳
端口默认 8769。

运行环境（必须）：
    source /opt/vita/aorta/ros/local_setup.bash
    export ZENOH_SESSION_CONFIG_URI=/opt/vita/aorta/edu/edu_session.json5
    export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
    export ROS_DOMAIN_ID=178
    export ROS_LOCALHOST_ONLY=1
    export PATH=/opt/vita/aorta/bin:/opt/vita/aorta/ros/bin:$PATH
"""
import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AORTA = "/opt/vita/aorta/bin/aorta"
W, H, Q = 640, 480, 80
REQ = ('{"request":[{"channel_id":0,"width":%d,"height":%d,"quality":%d,"undistort":false},'
       '{"channel_id":1,"width":%d,"height":%d,"quality":%d,"undistort":false}]}' % (W, H, Q, W, H, Q))

LOCK = threading.Lock()
STATE = {"left": b"", "right": b"", "t": 0.0, "n": 0, "err": "", "t0": 0.0, "fps": 0.0}
STOP = threading.Event()
MIN_INTERVAL = 0.02     # 两次调用的最小间隔（服务本身约 0.14s）
NUM_WORKERS = 10        # 并发采集线程：单线程~4fps，10路并发→15-20fps


def parse_jpegs(stdout: bytes):
    """从 aorta service call 的文本输出里抠出两段 JPEG（data: [...] 数组）。"""
    i = stdout.find(b"response:")
    if i < 0:
        return None, None
    body = stdout[i:]
    out, k = [], 0
    while k < len(body):
        j = body.find(b"data: [", k)
        if j < 0:
            break
        try:
            end = body.index(b"]", j)
        except ValueError:
            break
        nums = body[j + 8:end].split(b",")
        try:
            arr = bytes(int(x) for x in nums if x.strip())
        except ValueError:
            k = end + 1
            continue
        if arr:
            out.append(arr)
        k = end + 1
        if len(out) >= 2:
            break
    if not out:
        return None, None
    return out[0], (out[1] if len(out) > 1 else out[0])


def capture_loop():
    while not STOP.is_set():
        t0 = time.time()
        try:
            p = subprocess.run([AORTA, "service", "call", "/get_jpeg_images", REQ],
                               capture_output=True, timeout=15)
            if p.returncode == 0:
                L, R = parse_jpegs(p.stdout)
                if L:
                    with LOCK:
                        STATE["left"] = L
                        STATE["right"] = R
                        STATE["t"] = time.time()
                        STATE["n"] += 1
                        STATE["err"] = ""
                        _now = time.time()
                        if not STATE["t0"]:
                            STATE["t0"] = _now
                        _el = _now - STATE["t0"]
                        if _el > 0.5:
                            STATE["fps"] = STATE["n"] / _el
            else:
                with LOCK:
                    STATE["err"] = "rc=%s %s" % (p.returncode, (p.stderr or b"")[:80])
        except Exception as e:  # noqa: BLE001
            with LOCK:
                STATE["err"] = "%s: %s" % (type(e).__name__, e)
        dt = time.time() - t0
        if dt < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - dt)


class H(BaseHTTPRequestHandler):
    server_version = "vbot-stream/1.0"

    def log_message(self, *a):
        pass

    def handle_one_request(self):
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def _jpg(self):
        with LOCK:
            return STATE["left"], STATE["right"], STATE["t"]

    def do_GET(self):  # noqa: N802
        p = self.path.split("?")[0]
        with LOCK:
            L, R, t = STATE["left"], STATE["right"], STATE["t"]
            n, err = STATE["n"], STATE["err"]
        if p in ("/api/left.jpg", "/api/right.jpg"):
            b = L if p.endswith("left.jpg") else R
            if not b:
                return self._send(204, b"")
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            try:
                self.wfile.write(b)
            except Exception:  # noqa: BLE001
                pass
            return
        if p in ("/api/left.mjpg", "/api/right.mjpg"):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                last = 0.0
                while not STOP.is_set():
                    with LOCK:
                        b = STATE["left"] if p.endswith("left.mjpg") else STATE["right"]
                        ts = STATE["t"]
                    if not b:
                        time.sleep(0.05)
                        continue
                    if ts == last:
                        time.sleep(0.02)
                        continue
                    last = ts
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(b)).encode() + b"\r\n\r\n")
                    self.wfile.write(b)
                    self.wfile.write(b"\r\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        if p == "/api/health":
            self._send(200, json.dumps({"ok": not err, "n": n, "err": err,
                                        "t": round(t, 1), "fps": round(STATE["fps"], 1),
                                        "workers": NUM_WORKERS}).encode(), "application/json")
            return
        if p == "/":
            self._send(200, b"<meta charset=utf-8><img src=/api/left.mjpg style=width:640px>"
                            b"<h3>dog_stream OK</h3>", "text/html; charset=utf-8")
            return
        self._send(404, b"404")

    def _send(self, code, body, ctype="application/octet-stream"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:  # noqa: BLE001
            pass


def main(port=8769):
    for i in range(NUM_WORKERS):
        th = threading.Thread(target=capture_loop, name="capture%d" % i, daemon=True)
        th.start()
        time.sleep(0.03)   # 错开启动，避免同时冲击服务
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    srv.daemon_threads = True
    print("[stream] http://0.0.0.0:%d/" % port, flush=True)
    try:
        srv.serve_forever()
    finally:
        STOP.set()


if __name__ == "__main__":
    import sys
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8769)
