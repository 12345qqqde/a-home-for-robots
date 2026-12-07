#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GPT 视觉大脑 v2 —— 两段式: 快速人脸检测(mediapipe BlazeFace, ~5-30ms) -> 命中才截帧给 GPT 确认"是否在互动"
-> 确认后驱动狗做动作/表情/说话。

链路:
  左目 MJPEG(8769) --每帧--> FaceDetector(mediapipe) --有脸且够大/在画面内--> 截帧 --> VLM(gpt-6.2-sol) 确认
      |                                                                              |
      |<-- 没脸: 什么都不做，绝不瞎打招呼 --------------------------------------------+
      |
      +--> 确认 interacting -> dog_voice(18767 /api/chat): 表情/动作/说话 -> 大屏事件

HTTP :8910（供 inspect 大屏 8900 拉取）
  GET  /api/health  GET /api/vision
  POST /api/control {"action":"start"|"stop"}   POST /api/trigger
  POST /api/mock  直接喂一个确认结果联调（默认只表情/说话）
"""
import json
import os
import threading
import time
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

try:
    import mediapipe as mp
except Exception:  # noqa: BLE001
    mp = None

from vlm import chat_json

FRAME_URL = os.environ.get("DOG_FRAME_URL", "http://127.0.0.1:18769/api/left.jpg")
CHAT_URL = os.environ.get("DOG_CHAT_URL", "http://127.0.0.1:18767/api/chat")
PORT = int(os.environ.get("GPT_EYES_PORT", "8910"))

FACE_CONF = 0.50        # 人脸检测置信度
FACE_MIN_W = 42         # 人脸框最小宽度(px, 480宽画面): 更小=太远
FACE_MARGIN = 0.02      # 人脸框允许贴边
VLM_GAP = 2.5           # 两次 VLM 确认最小间隔
CONFIRM_COOLDOWN = 15.0 # 确认后的动作冷却
MAX_EVENTS = 40
LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "events.jsonl")

PROMPT = (
    "这是机器狗左目摄像头拍到的画面，前面检测到一张人脸。\n"
    "请判断：这个人是否正对着摄像头与机器狗互动？\n"
    "可接受的互动：打招呼/挥手/看镜头微笑/蹲下凑近/伸手/比耶/点赞。\n"
    "如果只是路过、背对、侧脸、看不清人脸、或画面里没人，interacting=false。\n"
    "只输出 JSON：\n"
    '{"interacting":true,"action":"wave|hello|squat|smile|reach|thumbs_up|none","confidence":0.0,"say":""}\n'
    "say 是要对这个人说的一句中文（≤15字，可为空）。"
)

# 互动类型 -> 狗的动作序列（表情/说话）
ACTION_MAP = {
    "wave": ["打个招呼"],
    "hello": ["打个招呼"],
    "squat": ["开心"],
    "smile": ["开心"],
    "reach": ["开心"],
    "thumbs_up": ["开心"],
}
SAY_DEFAULT = {
    "wave": "你好呀，我看到你在跟我打招呼！",
    "hello": "你好呀，我是小狗！",
    "squat": "你好呀，你蹲下来看我啦！",
    "smile": "你笑起来真好看！",
    "reach": "你好呀，来摸摸我吧！",
    "thumbs_up": "谢谢你的点赞！",
}


def jget(url, timeout=6):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def jpost(url, obj, timeout=30):
    data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def parse_json(text):
    if not text:
        return None
    i = text.find("{")
    if i < 0:
        return None
    depth = 0
    for j in range(i, len(text)):
        c = text[j]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[i:j + 1])
                except Exception:
                    return None
    return None


class FaceDetector:
    """mediapipe BlazeFace：快速、低负载（~5-30ms/帧）。"""

    def __init__(self):
        self.ok = False
        self.det = None
        if mp is None:
            return
        try:
            self.det = mp.solutions.face_detection.FaceDetection(
                model_selection=1, min_detection_confidence=FACE_CONF)
            self.ok = True
        except Exception:
            self.ok = False

    def detect(self, bgr):
        """返回 [(conf, cx, cy, wpx, hpx, xmin, ymin, xmax, ymax)]。"""
        if not self.ok:
            return []
        out = []
        try:
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            res = self.det.process(rgb)
            h, w = bgr.shape[:2]
            for d in (res.detections or []):
                bb = d.location_data.relative_bounding_box
                x0, y0 = bb.xmin, bb.ymin
                x1, y1 = x0 + bb.width, y0 + bb.height
                conf = float(d.score[0]) if d.score else 0.0
                out.append((conf, x0 + bb.width / 2, y0 + bb.height / 2,
                            int(bb.width * w), int(bb.height * h), x0, y0, x1, y1))
        except Exception:
            return out
        return out


class Eyes:
    def __init__(self):
        self.lock = threading.Lock()
        self.running = True
        self.frames = 0
        self.face_hits = 0
        self.calls = 0
        self.last_frame_ts = 0.0
        self.last_vlm = 0.0
        self.force = False
        self.last = None
        self.events = []
        self.last_action = {}
        self.last_confirm = None
        self.err = ""
        self.face = FaceDetector()
        self.faces_now = []

    # ---------- 事件 ----------
    def add_event(self, ev):
        ev["ts"] = time.time()
        with self.lock:
            self.events.append(ev)
            self.events = self.events[-MAX_EVENTS:]
            self.last = ev
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # ---------- 取帧 ----------
    def grab(self):
        try:
            raw = jget(FRAME_URL, timeout=5)
            return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        except Exception as e:
            self.err = f"取帧失败: {e}"
            return None

    # ---------- 快速人脸检测 ----------
    def scan_faces(self, img):
        self.frames += 1
        self.last_frame_ts = time.time()
        faces = []
        for (conf, cx, cy, wp, hp, x0, y0, x1, y1) in self.face.detect(img):
            big = wp >= FACE_MIN_W
            inside = (x0 > -FACE_MARGIN and y0 > -FACE_MARGIN and x1 < 1 + FACE_MARGIN and y1 < 1 + FACE_MARGIN)
            centered = abs(cx - 0.5) < 0.30 and abs(cy - 0.5) < 0.35
            faces.append({"conf": round(conf, 2), "w": wp, "h": hp, "cx": round(cx, 2),
                          "cy": round(cy, 2), "big": big, "inside": inside, "centered": centered})
        self.faces_now = faces
        if faces:
            self.face_hits += 1
        return faces

    @staticmethod
    def candidate(faces):
        """有脸、够大、在画面内 -> 值得让 GPT 看一眼。"""
        return any(f["big"] and f["inside"] for f in faces)

    # ---------- 执行 ----------
    def dispatch(self, verdict, mock=False):
        act = str(verdict.get("action") or "none").lower()
        say = str(verdict.get("say") or "").strip()[:40]
        acts = []
        if act in ACTION_MAP:
            now = time.time()
            if now - self.last_action.get(act, 0) < CONFIRM_COOLDOWN:
                return [{"cmd": "(冷却)", "ok": False, "cooldown": True}]
            self.last_action[act] = now
            for c in ACTION_MAP[act]:
                try:
                    r = jpost(CHAT_URL, {"text": c}, timeout=30)
                    acts.append({"cmd": c, "ok": bool(r.get("ok")), "reply": r.get("reply"),
                                 "detail": r.get("detail")})
                except Exception as e:
                    acts.append({"cmd": c, "ok": False, "reply": str(e)[:80]})
            msg = say or SAY_DEFAULT.get(act, "")
            if msg:
                try:
                    r = jpost(CHAT_URL, {"text": "说 " + msg}, timeout=30)
                    acts.append({"cmd": "说 " + msg, "ok": bool(r.get("ok")), "reply": r.get("reply")})
                except Exception as e:
                    acts.append({"cmd": "说 " + msg, "ok": False, "reply": str(e)[:80]})
        return acts

    # ---------- 主循环 ----------
    def loop(self):
        while True:
            try:
                if not self.running:
                    time.sleep(0.5)
                    continue
                img = self.grab()
                if img is None:
                    time.sleep(0.6)
                    continue
                faces = self.scan_faces(img)
                hot = self.force or self.candidate(faces)
                now = time.time()
                if hot and (now - self.last_vlm) >= VLM_GAP:
                    self.force = False
                    self.confirm(img, faces)
                    time.sleep(0.8)
                else:
                    time.sleep(0.25)
            except Exception:
                self.err = traceback.format_exc()[-300:]
                time.sleep(1)

    def confirm(self, img, faces):
        """有候选脸 -> 截帧给 GPT 判断是否真的在互动。"""
        self.last_vlm = time.time()
        self.calls += 1
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        if not ok:
            return
        try:
            text, info = chat_json(buf.tobytes(), PROMPT, timeout=90)
            v = parse_json(text) or {}
            interacting = bool(v.get("interacting")) and float(v.get("confidence") or 0) >= 0.45
            acts = self.dispatch(v) if interacting else []
            self.last_confirm = v
            self.add_event({
                "kind": "vision", "faces": len(faces),
                "face": faces[0] if faces else None,
                "interacting": interacting, "action": v.get("action"),
                "say": v.get("say"), "confidence": v.get("confidence"),
                "actions": acts, "ms": info.get("elapsed"), "model": info.get("model"),
            })
        except Exception as e:
            self.err = f"VLM 失败: {str(e)[:200]}"
            self.add_event({"kind": "error", "error": str(e)[:200]})

    def snapshot(self):
        with self.lock:
            return {
                "ok": True, "running": self.running, "frames": self.frames,
                "face_hits": self.face_hits, "calls": self.calls, "err": self.err,
                "frame_age": round(time.time() - self.last_frame_ts, 2) if self.last_frame_ts else None,
                "face_engine": "mediapipe-blazeface" if self.face.ok else "none",
                "faces_now": self.faces_now,
                "last": self.last, "events": self.events[-12:],
            }


EYES = Eyes()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/health"):
            return self._send({"ok": True, "running": EYES.running, "frames": EYES.frames,
                               "face_hits": EYES.face_hits, "calls": EYES.calls,
                               "err": EYES.err, "face_engine": "mediapipe" if EYES.face.ok else "none"})
        if self.path.startswith("/api/vision"):
            return self._send(EYES.snapshot())
        self._send({"err": "not found"}, 404)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        try:
            if self.path.startswith("/api/control"):
                a = body.get("action")
                if a == "start":
                    EYES.running = True
                elif a == "stop":
                    EYES.running = False
                return self._send({"ok": True, "running": EYES.running})
            if self.path.startswith("/api/trigger"):
                EYES.force = True
                return self._send({"ok": True, "queued": True})
            if self.path.startswith("/api/mock"):
                v = body.get("verdict") or body
                acts = EYES.dispatch(v, mock=True)
                EYES.add_event({"kind": "mock", "faces": int(body.get("faces", 1)),
                                "interacting": True, "action": v.get("action"),
                                "say": v.get("say"), "confidence": v.get("confidence"),
                                "actions": acts, "mock": True})
                return self._send({"ok": True, "actions": acts})
            self._send({"err": "not found"}, 404)
        except Exception as e:
            self._send({"ok": False, "err": str(e)[:200]}, 500)


def main():
    threading.Thread(target=EYES.loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print(f"[gpt_eyes] http://127.0.0.1:{PORT}/  frame={FRAME_URL} chat={CHAT_URL} "
          f"face={'mediapipe' if EYES.face.ok else 'none'}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
