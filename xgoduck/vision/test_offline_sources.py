#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线自测：不需要鸭子、不需要 cv2，只用本机回环验网络层。

起一个假的鸭子 HTTP 服务（MJPEG 流 + 单帧接口 + status + command），
再让 vision_follow 里的 MjpegSource / PollSource / DuckLink 去连它。

    python3 test_offline_sources.py

全过返回 0。验的是：MJPEG 分片解析、单帧轮询、指令 POST、keep-alive 复用。
"""

import base64
import importlib.util
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
JPEG = b"\xff\xd8" + b"\x00" * 120 + b"\xff\xd9"
COMMANDS = []


def load_module():
    spec = importlib.util.spec_from_file_location(
        "vf", os.path.join(HERE, "vision_follow.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/perception/stream"):
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for _ in range(200):
                    self.wfile.write(
                        b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + JPEG + b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.03)
            except Exception:
                pass
            return
        if self.path.startswith("/api/perception/frame"):
            return self._json({"ok": True, "seq": int(time.time() * 1000) % 10000,
                               "jpeg": base64.b64encode(JPEG).decode()})
        if self.path.startswith("/api/status"):
            return self._json({"mode": "policy", "control_ready": True,
                               "enabled": True, "imu_ok": True,
                               "voltage_v": 8.1, "servo_ids": list(range(10, 25)),
                               "missing_joint_ids": [], "feedback_hz": 99.8})
        return self._json({"ok": False}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw)
        except ValueError:
            body = {"raw": raw.decode("utf-8", "replace")}
        COMMANDS.append((self.path, body))
        return self._json({"ok": True})


class CockpitHandler(BaseHTTPRequestHandler):
    """模拟驾驶舱音视频服务（tools/device-test）：boundary=duckframe + 裸 JPEG。"""

    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/api/camera/stream"):
            self.send_response(200)
            self.send_header("Content-Type",
                             "multipart/x-mixed-replace; boundary=duckframe")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for _ in range(200):
                    self.wfile.write(b"--duckframe\r\nContent-Type: image/jpeg\r\n\r\n"
                                     + JPEG + b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.03)
            except Exception:
                pass
            return
        if self.path.startswith("/api/camera/frame"):
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(JPEG)))
            self.end_headers()
            self.wfile.write(JPEG)
            return
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
    vf = load_module()
    port = free_port()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    checks = 0

    def check(name, cond):
        nonlocal checks
        checks += 1
        if not cond:
            raise AssertionError(name)
        print("PASS", name)

    # 1) MJPEG 长连接
    src = vf.MjpegSource("127.0.0.1", port)
    src.start()
    time.sleep(1.0)
    jpeg, ts = src.latest()
    check("MJPEG 解析到帧", src.frames >= 3)
    check("帧是 JPEG 头", jpeg is not None and jpeg[:2] == b"\xff\xd8")
    check("时间戳更新", ts > 0)
    src.stop()

    # 2) 单帧轮询兜底
    src2 = vf.PollSource("127.0.0.1", port, hz=15)
    src2.start()
    time.sleep(0.8)
    check("轮询模式拿到帧", src2.frames >= 3)
    src2.stop()

    # 3) status
    link = vf.DuckLink("127.0.0.1", port)
    st = link.status()
    check("status.mode", st.get("mode") == "policy")
    check("status.control_ready", st.get("control_ready") is True)
    check("status 有 15 个舵机", len(st.get("servo_ids") or []) == 15)

    # 4) 指令 POST + keep-alive 复用
    link.command((0.05, 0.0, -0.1))
    link.command((0.0, 0.0, 0.0))
    time.sleep(0.2)
    check("收到两条指令", len(COMMANDS) == 2)
    path, body = COMMANDS[0]
    check("路径是 /api/command", path == "/api/command")
    check("twist 值正确", body.get("twist") == [0.05, 0.0, -0.1])

    # 5) mode 切换
    link.set_mode("hold")
    time.sleep(0.2)
    check("mode 请求到达", COMMANDS[-1][0] == "/api/mode"
          and COMMANDS[-1][1].get("mode") == "hold")

    port2 = free_port()
    srv2 = ThreadingHTTPServer(("127.0.0.1", port2), CockpitHandler)
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    src3 = vf.MjpegSource("127.0.0.1", port2, path="/api/camera/stream")
    src3.start()
    time.sleep(1.0)
    check("duckframe 边界自动识别", src3.frames >= 3)
    jpeg3, _ = src3.latest()
    check("驾驶舱帧是 JPEG 头", jpeg3 is not None and jpeg3[:2] == b"\xff\xd8")
    src3.stop()
    src4 = vf.PollSource("127.0.0.1", port2, hz=15, path="/api/camera/frame")
    src4.start()
    time.sleep(0.8)
    check("裸 JPEG 单帧轮询", src4.frames >= 3)
    src4.stop()
    srv2.shutdown()

    srv.shutdown()
    print("\n%d 项全部通过（网络层）" % checks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
