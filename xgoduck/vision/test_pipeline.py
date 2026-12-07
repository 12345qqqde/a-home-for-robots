#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端到端自测：假鸭子 + 真模型 + 真画面，跑完整的 --live 主循环。

    python3 test_pipeline.py

用鸭子相机实拍的那张 1080p 帧当视频源，起一个本地假鸭子服务：
  GET  /api/perception/stream  按 8 fps 重复推这一帧
  GET  /api/status             返回 policy / control_ready
  POST /api/command            记录 twist
然后直接调 vision_follow.main(--live)，验：
  * 主循环真跑起来、能检出人
  * 发出去的指令里有非零 twist（人在画面左侧 -> 应当左转，wz > 0）
  * 退出前最后一条是零 twist
不需要 S100，也不需要鸭子。
"""

import importlib.util
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("DUCK_MODEL") or os.path.join(HERE, "models", "yolov8n.onnx")
MODEL_FALLBACK = r"D:\RobotQu\XGO-Duck\镜像\xgoduck_runtime_arduino\python\models\yolov8n.onnx"
FRAME = os.path.join(HERE, "testdata", "cam-frame.jpg")
FRAME_FALLBACK = r"D:\RobotQu\XGO-Duck\perception\hw_test\cam_snapshot.jpg"
COMMANDS = []
MODES = []
MODE_STATE = {"mode": "hold"}  # 初始 hold，用来验证 --set-policy 真的切了


def load_module():
    spec = importlib.util.spec_from_file_location(
        "vf", os.path.join(HERE, "vision_follow.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    jpeg = b""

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
                for _ in range(600):
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                                     + Handler.jpeg + b"\r\n")
                    self.wfile.flush()
                    time.sleep(1.0 / 8.0)
            except Exception:
                pass
            return
        if self.path.startswith("/api/status"):
            return self._json({"mode": MODE_STATE["mode"], "control_ready": True,
                               "enabled": True, "imu_ok": True, "voltage_v": 8.1,
                               "servo_ids": list(range(10, 25)),
                               "missing_joint_ids": [], "feedback_hz": 99.8})
        return self._json({"ok": False}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw)
        except ValueError:
            body = {}
        if self.path.startswith("/api/command"):
            COMMANDS.append(body.get("twist") or [0, 0, 0])
        elif self.path.startswith("/api/mode"):
            MODES.append(body.get("mode"))
            MODE_STATE["mode"] = body.get("mode") or MODE_STATE["mode"]
        return self._json({"ok": True})


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _resolve(path, fallback):
    if os.path.isfile(path):
        return path
    if fallback and os.path.isfile(fallback):
        print("用备选路径:", fallback)
        return fallback
    return path


def main():
    model = _resolve(MODEL, MODEL_FALLBACK)
    frame = _resolve(FRAME, FRAME_FALLBACK)
    if not os.path.isfile(model):
        print("找不到模型:", model)
        return 2
    if not os.path.isfile(frame):
        print("找不到测试帧:", frame)
        return 2
    with open(frame, "rb") as fh:
        Handler.jpeg = fh.read()
    print("测试帧 %d KB" % (len(Handler.jpeg) // 1024))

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

    backend = os.environ.get("DUCK_BACKEND", "dnn")
    print("跑 4 秒 live 主循环（backend=%s）……" % backend)
    t0 = time.time()
    code = vf.main([
        "--duck", "127.0.0.1", "--port", str(port),
        "--live", "--set-policy", "--seconds", "4", "--hz", "8",
        "--backend", backend, "--model", model,
    ])
    dur = time.time() - t0
    srv.shutdown()
    print("主循环返回 %s，耗时 %.1f 秒，收到 %d 条指令，%d 次 mode 切换"
          % (code, dur, len(COMMANDS), len(MODES)))

    check("main 返回 0", code == 0)
    check("跑够约 4 秒", 3.0 <= dur <= 12.0)
    check("收到指令", len(COMMANDS) >= 3)
    check("切过 policy", "policy" in MODES)
    nz = [c for c in COMMANDS if abs(c[0]) > 1e-6 or abs(c[2]) > 1e-6]
    check("有非零 twist（真的在跟）", len(nz) >= 1)
    check("最后一条归零", all(abs(v) < 1e-9 for v in COMMANDS[-1]))
    left = [c for c in COMMANDS if c[2] > 1e-6]
    check("人在画面左侧 -> 出现左转 wz>0", len(left) >= 1)

    print("\n%d 项通过（端到端，真模型 + 真画面 + live 下发）" % checks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
