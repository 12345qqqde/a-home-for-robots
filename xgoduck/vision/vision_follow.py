#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S100 侧视觉跟随：拉鸭子画面做检测，把 twist 发回 9527。

链路
    鸭子 :9527 /api/perception/stream   (MJPEG, boundary=frame)
      -> 本机解码 -> 检测 -> 选目标 -> 跟随律 -> 鸭子 :9527 /api/command

三种用法
    --probe   只测链路、分辨率、帧率，不识别也不发指令
    默认      dry-run：检测并打印建议指令，不发运动
    --live    真发指令（限速默认 0.10 m/s，必须显式打开）

安全
    * 主循环按 --hz 跑，看门狗线程在 500 ms 没有新指令时补零 twist
    * 画面超过 500 ms 没更新，直接归零并停发
    * 任何异常都归零，不向外抛
    * 目标丢失超过 0.6 s 归零；带 --search 时原地转着找

依赖
    python3 -c "import cv2, numpy" 能过就行（ubuntu 上 pip install opencv-python-headless numpy）
    模型：yolov8n.onnx，鸭子板端 python/models/yolov8n.onnx 直接拷过来
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import threading
import time
import urllib.request

DEFAULT_PORT = 9527
PERSON_CLASS = 0
DEFAULT_HBM = "/opt/hobot/model/s100/basic/yolo11n_detect_nashe_640x640_nv12.hbm"


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


# ------------------------------------------------------------------ HTTP
class DuckLink:
    """向鸭子发指令。keep-alive 一条连接，失败就丢掉重连。"""

    def __init__(self, host, port=DEFAULT_PORT, timeout=0.25):
        self.host, self.port, self.timeout = host, port, timeout
        self._conn = None
        self._lock = threading.Lock()

    def close(self):
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None

    def _request(self, method, path, body=None, timeout=None):
        import http.client

        timeout = self.timeout if timeout is None else timeout
        payload = None if body is None else json.dumps(body, separators=(",", ":"))
        with self._lock:
            if self._conn is None:
                self._conn = http.client.HTTPConnection(
                    self.host, self.port, timeout=timeout
                )
            try:
                headers = {"Content-Type": "application/json"} if payload else {}
                self._conn.request(method, path, body=payload, headers=headers)
                resp = self._conn.getresponse()
                raw = resp.read()
                status = resp.status
            except Exception:
                try:
                    self._conn.close()
                except Exception:
                    pass
                self._conn = None
                raise
        if status >= 400:
            raise RuntimeError("HTTP %d %s" % (status, raw[:160]))
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except ValueError:
            return {"raw": raw.decode("utf-8", "replace")}

    def status(self):
        return self._request("GET", "/api/status", timeout=1.5)

    def set_mode(self, mode):
        return self._request("POST", "/api/mode", {"mode": mode}, timeout=1.5)

    def command(self, twist, head=None, mouth=0.0):
        body = {"twist": [float(v) for v in twist]}
        if head is not None:
            body["head"] = [float(v) for v in head]
            body["mouth"] = float(mouth)
        return self._request("POST", "/api/command", body, timeout=0.4)


# ------------------------------------------------------------- 视频源
class MjpegSource(threading.Thread):
    """读 MJPEG 长连接，只留最新帧。boundary 从 Content-Type 自动识别。

    三种流都能吃：
      * 自改运行时 /api/perception/stream        boundary=frame
      * 驾驶舱代理 /api/media/camera/stream      boundary=duckframe，需 X-Device-Test: 1
      * 直连音视频服务 9528 /api/camera/stream   同上
    没有 boundary 时按 JPEG 的 FF D8 ... FF D9 自己切。
    """

    def __init__(self, host, port=DEFAULT_PORT, path="/api/perception/stream",
                 timeout=3.0, headers=None, boundary=None):
        super().__init__(daemon=True)
        self.host, self.port, self.path, self.timeout = host, port, path, timeout
        self.headers = dict(headers or {})
        self._boundary = ("--" + boundary).encode() if boundary else None
        self._boundary_locked = bool(boundary)
        self._lock = threading.Lock()
        self._latest = None
        self._ts = 0.0
        self.seq = 0
        self.frames = 0
        self.errors = 0
        self.last_error = ""
        self.stop_evt = threading.Event()

    def latest(self):
        with self._lock:
            return self._latest, self._ts

    def _store(self, jpeg):
        with self._lock:
            self._latest = jpeg
            self._ts = time.monotonic()
            self.seq += 1
            self.frames += 1

    def stop(self):
        self.stop_evt.set()

    def _detect_boundary(self, resp):
        if self._boundary_locked:
            return
        try:
            ctype = resp.headers.get("Content-Type", "") or ""
        except Exception:  # noqa: BLE001
            ctype = ""
        m = re.search(r'boundary="?([^;"]+)"?', ctype, re.I)
        if m:
            self._boundary = b"--" + m.group(1).strip().encode()
            log("[mjpeg] boundary =", self._boundary.decode("ascii", "replace"))
        else:
            self._boundary = None
            log("[mjpeg] 响应没有 boundary，按 JPEG 头尾切帧")

    def run(self):
        url = "http://%s:%d%s" % (self.host, self.port, self.path)
        while not self.stop_evt.is_set():
            try:
                hdrs = {"User-Agent": "s100-follow/1"}
                hdrs.update(self.headers)
                req = urllib.request.Request(url, headers=hdrs)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    self._detect_boundary(resp)
                    # read1 只返回已到的数据；read(8192) 会攒够 8KB 才返回，
                    # 在 15 KB/帧的流上等于给每帧加半秒延迟。
                    reader = getattr(resp, "read1", None) or resp.read
                    buf = b""
                    while not self.stop_evt.is_set():
                        chunk = reader(8192)
                        if not chunk:
                            break
                        buf = self._parse(buf + chunk)
            except Exception as exc:  # noqa: BLE001
                self.errors += 1
                self.last_error = str(exc)
                if self.stop_evt.wait(0.5):
                    return
            if self.stop_evt.wait(0.1):
                return

    def _parse(self, buf):
        if self._boundary:
            bnd = self._boundary
            while True:
                i = buf.find(bnd)
                if i < 0:
                    return buf[-64:]
                j = buf.find(b"\r\n\r\n", i)
                if j < 0:
                    return buf[i:]
                k = buf.find(bnd, j + 4)
                if k < 0:
                    return buf[i:]
                body = buf[j + 4:k].strip(b"\r\n")
                if body[:2] == b"\xff\xd8":
                    self._store(body)
                buf = buf[k:]
        return self._parse_raw(buf)

    def _parse_raw(self, buf):
        while True:
            i = buf.find(b"\xff\xd8")
            if i < 0:
                return b"\xff" if buf.endswith(b"\xff") else b""
            j = buf.find(b"\xff\xd9", i + 2)
            if j < 0:
                return buf[i:]
            self._store(buf[i:j + 2])
            buf = buf[j + 2:]


class PollSource(threading.Thread):
    """兜底：轮询单帧。兼容两种返回：JSON+base64（自改运行时）和裸 JPEG（驾驶舱）。"""

    def __init__(self, host, port=DEFAULT_PORT, hz=8.0,
                 path="/api/perception/frame", headers=None):
        super().__init__(daemon=True)
        self.host, self.port, self.hz = host, port, hz
        self.path = path
        self.headers = dict(headers or {})
        self._lock = threading.Lock()
        self._latest = None
        self._ts = 0.0
        self.seq = 0
        self.frames = 0
        self.errors = 0
        self.last_error = ""
        self.stop_evt = threading.Event()

    def latest(self):
        with self._lock:
            return self._latest, self._ts

    def stop(self):
        self.stop_evt.set()

    def run(self):
        url = "http://%s:%d%s" % (self.host, self.port, self.path)
        period = 1.0 / max(1.0, self.hz)
        while not self.stop_evt.is_set():
            t0 = time.monotonic()
            try:
                hdrs = {"User-Agent": "s100-follow/1"}
                hdrs.update(self.headers)
                req = urllib.request.Request(url, headers=hdrs)
                with urllib.request.urlopen(req, timeout=2.0) as resp:
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                    raw = resp.read()
                jpeg = None
                if "json" in ctype or raw[:1] == b"{":
                    data = json.loads(raw.decode("utf-8", "replace"))
                    if data.get("ok") and data.get("jpeg"):
                        jpeg = base64.b64decode(data["jpeg"])
                elif raw[:2] == b"\xff\xd8":
                    jpeg = raw
                if jpeg:
                    with self._lock:
                        self._latest = jpeg
                        self._ts = time.monotonic()
                        self.seq += 1
                        self.frames += 1
            except Exception as exc:  # noqa: BLE001
                self.errors += 1
                self.last_error = str(exc)
            self.stop_evt.wait(max(0.0, period - (time.monotonic() - t0)))


class DevSource(threading.Thread):
    """直接开本机 UVC 相机（--dev 0 或 /dev/video0），存最新一帧的 JPEG。"""

    def __init__(self, dev, width=1280, height=720, fps=15, quality=80):
        super().__init__(daemon=True)
        self.dev = int(dev) if str(dev).isdigit() else str(dev)
        self.width, self.height, self.fps = width, height, fps
        self.quality = quality
        self._lock = threading.Lock()
        self._latest = None
        self._ts = 0.0
        self.seq = 0
        self.frames = 0
        self.errors = 0
        self.last_error = ""
        self.stop_evt = threading.Event()

    def latest(self):
        with self._lock:
            return self._latest, self._ts

    def stop(self):
        self.stop_evt.set()

    def run(self):
        import cv2

        cap = cv2.VideoCapture(self.dev, cv2.CAP_ANY)
        if not cap.isOpened():
            self.errors += 1
            self.last_error = "打不开相机 %s" % self.dev
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        period = 1.0 / max(1.0, self.fps)
        try:
            while not self.stop_evt.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    self.errors += 1
                    self.last_error = "读帧失败"
                    time.sleep(0.1)
                    continue
                ok, buf = cv2.imencode(".jpg", frame,
                                       [int(cv2.IMWRITE_JPEG_QUALITY), self.quality])
                if ok:
                    with self._lock:
                        self._latest = buf.tobytes()
                        self._ts = time.monotonic()
                        self.seq += 1
                        self.frames += 1
                self.stop_evt.wait(period)
        finally:
            cap.release()


# --------------------------------------------------------------- 检测
class DnnYolo:
    """cv2.dnn 跑 ONNX。够用的兜底档，BPU 见 README 的替换说明。"""

    def __init__(self, model_path, imgsz=640, conf=0.35, iou=0.45, threads=2):
        import cv2
        import numpy as np

        if not os.path.isfile(model_path):
            raise SystemExit("模型不存在: %s" % model_path)
        self.cv2, self.np = cv2, np
        self.model_path = model_path
        self.imgsz, self.conf, self.iou = imgsz, conf, iou
        self.net = cv2.dnn.readNetFromONNX(model_path)
        cv2.setNumThreads(threads)
        self.infer_ms = 0.0

    def _letterbox(self, img):
        cv2, np = self.cv2, self.np
        h, w = img.shape[:2]
        r = min(self.imgsz / float(w), self.imgsz / float(h))
        nw, nh = int(round(w * r)), int(round(h * r))
        resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.imgsz, self.imgsz, 3), 114, dtype=np.uint8)
        dx, dy = (self.imgsz - nw) // 2, (self.imgsz - nh) // 2
        canvas[dy:dy + nh, dx:dx + nw] = resized
        blob = cv2.dnn.blobFromImage(
            canvas, 1.0 / 255.0, (self.imgsz, self.imgsz), swapRB=True, crop=False
        )
        return blob, r, dx, dy

    def __call__(self, frame, want_person_only=True):
        cv2, np = self.cv2, self.np
        h, w = frame.shape[:2]
        t0 = time.monotonic()
        blob, r, dx, dy = self._letterbox(frame)
        self.net.setInput(blob)
        out = np.squeeze(self.net.forward())
        if out.ndim != 2:
            return []
        if out.shape[0] < out.shape[1]:      # (84, 8400) -> (8400, 84)
            out = out.T
        boxes, scores = out[:, :4], out[:, 4:]
        if not scores.shape[1]:
            return []
        cls = np.zeros(len(scores), dtype=np.int32)
        if want_person_only:
            person = scores[:, PERSON_CLASS]
        else:
            cls = scores.argmax(axis=1)
            person = scores.max(axis=1)
        keep = person > self.conf
        if not keep.any():
            self.infer_ms = (time.monotonic() - t0) * 1000.0
            return []
        xywh = boxes[keep]
        confs = person[keep]
        classes = cls[keep]
        tlwh = np.empty_like(xywh)
        tlwh[:, 0] = xywh[:, 0] - xywh[:, 2] / 2.0
        tlwh[:, 1] = xywh[:, 1] - xywh[:, 3] / 2.0
        tlwh[:, 2:] = xywh[:, 2:]
        idxs = cv2.dnn.NMSBoxes(tlwh.tolist(), confs.tolist(), self.conf, self.iou)
        dets = []
        for i in np.array(idxs).reshape(-1):
            x, y, bw, bh = tlwh[i]
            x1 = (x - dx) / r
            y1 = (y - dy) / r
            x2 = (x + bw - dx) / r
            y2 = (y + bh - dy) / r
            dets.append(
                {
                    "box": (x1, y1, x2, y2),
                    "conf": float(confs[i]),
                    "cls": int(classes[i]),
                }
            )
        self.infer_ms = (time.monotonic() - t0) * 1000.0
        return dets


def start_media_camera(host, port, headers=None, timeout=8.0):
    """驾驶舱的音视频服务默认不启动相机，先 POST 一下。

    走 9527 代理时是 /api/media/camera/start，直连 9528 时是 /api/camera/start。
    只开相机，不动舵机、不改模式。
    """
    hdrs = {"X-Device-Test": "1", "Content-Type": "application/json"}
    hdrs.update(headers or {})
    last = None
    for p in ("/api/media/camera/start", "/api/camera/start"):
        try:
            req = urllib.request.Request(
                "http://%s:%d%s" % (host, port, p), data=b"{}",
                headers=hdrs, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                resp.read()
            log("已请求启动相机:", p)
            return True
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise RuntimeError(str(last))


def build_detector(backend, model_path, conf):
    """按后端造检测器。bpu 用板载 hbm，dnn 用 ONNX 兜底。"""
    if backend == "bpu":
        from bpu_detector import BpuYolo
        path = model_path
        if not path or not str(path).endswith(".hbm"):
            path = DEFAULT_HBM   # 传进来的是 onnx 就换成板载 hbm
        return BpuYolo(path, conf=conf)
    return DnnYolo(model_path or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "models", "yolov8n.onnx"),
        conf=conf)


# ------------------------------------------------------ 选目标 + 跟随律
def pick_target(dets, width, height):
    best, best_score = None, 0.0
    for d in dets:
        x1, y1, x2, y2 = d["box"]
        bw, bh = x2 - x1, y2 - y1
        if bw < 12 or bh < 24:
            continue
        cx = (x1 + x2) / 2.0
        center_bonus = 1.0 + 0.6 * (1.0 - min(1.0, abs(cx - width / 2.0) / (width / 2.0)))
        score = bw * bh * center_bonus
        if score > best_score:
            best, best_score = d, score
    return best


class Follower:
    """bbox -> twist。纯逻辑，方便离线验算。"""

    def __init__(self, max_vx=0.10, max_wz=0.45, h_desired=0.45,
                 deadband_x=0.08, deadband_h=0.06, k_yaw=0.9, k_vx=0.9,
                 alpha=0.35):
        self.max_vx, self.max_wz = max_vx, max_wz
        self.h_desired = h_desired
        self.deadband_x, self.deadband_h = deadband_x, deadband_h
        self.k_yaw, self.k_vx, self.alpha = k_yaw, k_vx, alpha
        self._twist = [0.0, 0.0, 0.0]

    @staticmethod
    def _clamp(v, lo, hi):
        return lo if v < lo else hi if v > hi else v

    def reset(self):
        self._twist = [0.0, 0.0, 0.0]

    def compute(self, target, width, height):
        if target is None:
            self.reset()
            return (0.0, 0.0, 0.0)
        x1, y1, x2, y2 = target["box"]
        cx, bh = (x1 + x2) / 2.0, (y2 - y1)
        x_err = (cx - width / 2.0) / (width / 2.0)
        h_ratio = bh / float(height)
        wz = 0.0 if abs(x_err) < self.deadband_x else -self.k_yaw * x_err
        vx = 0.0
        if abs(h_ratio - self.h_desired) > self.deadband_h:
            vx = self.k_vx * (self.h_desired - h_ratio)
        wz = self._clamp(wz, -self.max_wz, self.max_wz)
        vx = self._clamp(vx, -self.max_vx, self.max_vx)
        a = self.alpha
        self._twist = [
            a * vx + (1 - a) * self._twist[0],
            0.0,
            a * wz + (1 - a) * self._twist[2],
        ]
        return tuple(self._twist)


# ------------------------------------------------------------ 看门狗
class Watchdog(threading.Thread):
    def __init__(self, link, timeout=0.5):
        super().__init__(daemon=True)
        self.link, self.timeout = link, timeout
        self.last_ok = time.monotonic()
        self.stop_evt = threading.Event()
        self.fired = 0
        self.armed = False

    def beat(self):
        self.last_ok = time.monotonic()

    def stop(self):
        self.stop_evt.set()

    def run(self):
        while not self.stop_evt.wait(0.05):
            if not self.armed:
                continue
            if time.monotonic() - self.last_ok > self.timeout:
                try:
                    self.link.command((0.0, 0.0, 0.0))
                    self.fired += 1
                    self.last_ok = time.monotonic()
                    log("[watchdog] 补零 twist，累计 %d 次" % self.fired)
                except Exception as exc:  # noqa: BLE001
                    log("[watchdog] 补零失败:", exc)
                    self.last_ok = time.monotonic() - self.timeout + 0.2


# --------------------------------------------------------------- 主流程
STATUS_KEYS = ("mode", "control_ready", "enabled", "input_source", "voltage_v",
               "servo_ids", "missing_joint_ids", "imu_ok", "feedback_hz",
               "last_error")


def probe(link, src, seconds=5.0):
    st = link.status()
    brief = {k: st.get(k) for k in STATUS_KEYS if k in st}
    if isinstance(brief.get("servo_ids"), list):
        brief["servo_ids"] = len(brief["servo_ids"])
    log("status:", json.dumps(brief, ensure_ascii=False))
    t0 = time.monotonic()
    f0 = src.frames
    last_seq = -1
    sizes = []
    while time.monotonic() - t0 < seconds:
        time.sleep(0.2)
        jpeg, _ = src.latest()
        if jpeg and src.seq != last_seq:
            last_seq = src.seq
            sizes.append(len(jpeg))
    dur = time.monotonic() - t0
    fps = (src.frames - f0) / dur if dur > 0 else 0.0
    avg = sum(sizes) / len(sizes) if sizes else 0
    log("视频: %.1f 帧/%.1f 秒 = %.1f fps，单帧平均 %.1f KB，错误 %d %s"
        % (src.frames - f0, dur, fps, avg / 1024.0, src.errors,
           ("(" + src.last_error[:80] + ")") if src.last_error else ""))
    jpeg, _ = src.latest()
    if jpeg:
        import cv2
        import numpy as np
        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is not None:
            log("分辨率: %dx%d，BGR 通道 %d" % (img.shape[1], img.shape[0], img.shape[2]))
    else:
        log("没有拿到任何帧 —— 先查鸭子 9527 的 /api/perception/stream")


def main(argv=None):
    ap = argparse.ArgumentParser(description="S100 侧鸭子视觉跟随")
    ap.add_argument("--duck", default=os.environ.get("DUCK_HOST", "192.168.1.104"))
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--backend", choices=("dnn", "bpu"), default="dnn",
                    help="dnn=ONNX/CPU 兜底，bpu=板载 hbm（RDK S100P 上可用）")
    ap.add_argument("--model", default=None,
                    help="模型路径，不给就用该后端的默认值")
    ap.add_argument("--source", choices=("stream", "poll"), default="stream")
    ap.add_argument("--stream-path", default="/api/perception/stream",
                    help="MJPEG 路径；驾驶舱用 /api/media/camera/stream 或 /api/camera/stream")
    ap.add_argument("--poll-path", default="/api/perception/frame")
    ap.add_argument("--start-camera", action="store_true",
                    help="先让驾驶舱音视频服务打开相机（它默认不启动）")
    ap.add_argument("--stream-header", action="append", default=[],
                    help='额外请求头，可重复，如 "X-Device-Test: 1"')
    ap.add_argument("--dev", default=None,
                    help="直接开本机相机，如 0 或 /dev/video0；给了就不连鸭子取流")
    ap.add_argument("--dev-size", default="1280x720")
    ap.add_argument("--dev-fps", type=float, default=15.0)
    ap.add_argument("--live", action="store_true", help="真发运动指令")
    ap.add_argument("--probe", action="store_true", help="只测链路，不识别")
    ap.add_argument("--set-policy", action="store_true",
                    help="--live 前如果不在 policy 模式，自动切过去")
    ap.add_argument("--hz", type=float, default=20.0)
    ap.add_argument("--max-vx", type=float, default=0.10)
    ap.add_argument("--max-wz", type=float, default=0.45)
    ap.add_argument("--h-desired", type=float, default=0.45)
    ap.add_argument("--conf", type=float, default=0.35)
    ap.add_argument("--seconds", type=float, default=0.0, help="跑多久退出，0=常驻")
    ap.add_argument("--search", action="store_true", help="丢目标后原地转着找")
    args = ap.parse_args(argv)

    link = DuckLink(args.duck, args.port)
    log("鸭子:", args.duck, "端口", args.port)

    hdrs = {}
    for item in args.stream_header:
        if ":" in item:
            k, v = item.split(":", 1)
            hdrs[k.strip()] = v.strip()
    if args.stream_path.startswith("/api/media/") and "X-Device-Test" not in hdrs:
        hdrs["X-Device-Test"] = "1"      # 驾驶舱代理的流接口要求这个头

    if args.start_camera:
        try:
            start_media_camera(args.duck, args.port, hdrs)
            time.sleep(1.0)
        except Exception as exc:  # noqa: BLE001
            log("启动相机失败:", exc)

    if args.dev is not None:
        try:
            dw, dh = [int(v) for v in str(args.dev_size).lower().split("x")]
        except ValueError:
            dw, dh = 1280, 720
        src = DevSource(args.dev, width=dw, height=dh, fps=args.dev_fps)
        log("视频源: 本机相机", args.dev, "%dx%d@%g" % (dw, dh, args.dev_fps))
    elif args.source == "poll":
        src = PollSource(args.duck, args.port, path=args.poll_path, headers=hdrs)
        log("视频源: 轮询 http://%s:%d%s" % (args.duck, args.port, args.poll_path))
    else:
        src = MjpegSource(args.duck, args.port, path=args.stream_path, headers=hdrs)
        log("视频源: MJPEG http://%s:%d%s" % (args.duck, args.port, args.stream_path))
    src.start()

    if args.probe:
        try:
            probe(link, src)
        finally:
            src.stop()
        return 0

    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
    except ImportError as exc:
        log("缺依赖:", exc, "-> pip install opencv-python-headless numpy")
        src.stop()
        return 2

    det = build_detector(args.backend, args.model, args.conf)
    fol = Follower(max_vx=args.max_vx, max_wz=args.max_wz,
                   h_desired=args.h_desired)
    log("后端: %s | 模型: %s | 限速 vx=%.3f wz=%.2f | %s"
        % (args.backend, getattr(det, "model_path", args.model), args.max_vx,
           args.max_wz, "LIVE" if args.live else "dry-run"))

    # 等第一帧
    t0 = time.monotonic()
    while src.latest()[0] is None and time.monotonic() - t0 < 8.0:
        time.sleep(0.1)
    jpeg, _ = src.latest()
    if jpeg is None:
        log("8 秒没拿到画面，退出。看 src.errors:", src.errors, src.last_error)
        src.stop()
        return 3

    try:
        st = link.status()
    except Exception as exc:  # noqa: BLE001
        st = {}
        log("读不到鸭子 status:", exc)
    if args.live:
        if not st:
            log("--live 要先连上鸭子（--duck 的 IP 对不对、同不同网段）")
            src.stop()
            return 4
        if not st.get("control_ready"):
            log("control_ready=false，先别动。missing=%s last_error=%s"
                % (st.get("missing_joint_ids"), st.get("last_error")))
            src.stop()
            return 4
        if st.get("mode") != "policy":
            if args.set_policy:
                link.set_mode("policy")
                log("已切 policy")
            else:
                log("当前 mode=%s，不是 policy。加 --set-policy 再跑" % st.get("mode"))
                src.stop()
                return 5

    wd = None
    if args.live:                      # dry-run 不挂看门狗，免得对着不存在的鸭子超时
        wd = Watchdog(link, timeout=0.5)
        wd.start()
        wd.armed = True

    period = 1.0 / max(1.0, args.hz)
    lost_since = None
    search_dir = 1.0
    last_print = 0.0
    last_stale_log = 0.0
    loop_n = 0
    t_stat = time.monotonic()
    zero = (0.0, 0.0, 0.0)
    started = time.monotonic()
    code = 0
    try:
        while True:
            loop_t0 = time.monotonic()
            if args.seconds and time.monotonic() - started > args.seconds:
                log("到时退出")
                break
            jpeg, ts = src.latest()
            age = time.monotonic() - ts if ts else 1e9
            if jpeg is None or age > 0.5:
                if time.monotonic() - last_stale_log > 1.0:
                    log("画面 %.2fs 没更新，归零" % age)
                    last_stale_log = time.monotonic()
                if args.live:
                    link.command(zero)
                    wd.beat()
                time.sleep(0.05)
                continue

            frame = cv2.imdecode(numpy.frombuffer(jpeg, numpy.uint8), cv2.IMREAD_COLOR)
            if frame is None:
                log("解码失败，跳过")
                time.sleep(0.02)
                continue
            h, w = frame.shape[:2]
            dets = det(frame)
            target = pick_target(dets, w, h)

            if target is None:
                if lost_since is None:
                    lost_since = time.monotonic()
                lost = time.monotonic() - lost_since
                if args.search and lost > 0.6:
                    if lost > 0.6 + 2.0:
                        search_dir = -search_dir
                        lost_since = time.monotonic()
                    twist = (0.0, 0.0, search_dir * 0.25)
                else:
                    twist = zero
                    fol.reset()
            else:
                lost_since = None
                twist = fol.compute(target, w, h)

            if args.live:
                link.command(twist)
                wd.beat()

            loop_n += 1
            now = time.monotonic()
            if now - last_print > 0.5:
                fps_now = loop_n / max(1e-6, now - t_stat)
                loop_n, t_stat = 0, now
                last_print = now
                if target is None:
                    info = "目标 -"
                else:
                    x1, y1, x2, y2 = target["box"]
                    info = "目标 %.2f 框高 %.0f%% 中心 x=%.0f" % (
                        target["conf"], (y2 - y1) / h * 100.0, (x1 + x2) / 2.0)
                log("loop=%.1fHz 推理=%.0fms %s | twist=(%.3f, 0.000, %.3f)%s"
                    % (fps_now, det.infer_ms, info, twist[0], twist[2],
                       "" if args.live else " [dry]"))

            sleep = period - (time.monotonic() - loop_t0)
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        log("收到 Ctrl-C")
    except Exception as exc:  # noqa: BLE001
        log("异常退出:", repr(exc))
        code = 1
    finally:
        try:
            if args.live:
                link.command(zero)
        except Exception:
            pass
        if wd is not None:
            wd.armed = False
            wd.stop()
        src.stop()
        time.sleep(0.2)
        log("已退出，末帧 seq=%d 错误=%d" % (src.seq, src.errors))
    return code


if __name__ == "__main__":
    sys.exit(main())
