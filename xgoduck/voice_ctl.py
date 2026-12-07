#!/usr/bin/env python3
"""S100 语音闭环：鸭子麦克风 -> Vosk 离线识别 -> 意图 -> 控制

链路：
  GET http://<duck>/api/media/audio/stream  (X-Device-Test: 1, 24kHz s16 mono)
    -> 能量 VAD 切句 -> 重采样 16k -> Vosk 中文小模型
    -> 意图匹配 -> 执行（鸭子动作 / 任意 HTTP 设备）

用法：
  python3 voice_ctl.py --transcript "坐下"          # 只测意图映射，不录音
  python3 voice_ctl.py --once                       # 抓一句话，识别并执行
  python3 voice_ctl.py --listen                     # 常驻监听
  python3 voice_ctl.py --wav /path/x.wav            # 识别已有音频

设计要点：
  - 唤醒词「小鸭小鸭」可选：--require-wake，命中后 8 秒内指令有效
  - 所有鸭子动作走限幅（vx<=0.2 vy<=0.3 wz<=1.0），结束自动归零
  - 其他设备用 --actions extra_actions.json 扩展，支持 {"type":"http", ...}
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import wave

import numpy as np

DUCK_HOST = os.environ.get("DUCK_HOST", "172.20.10.6")
DUCK_PORT = 9527
STREAM_PATH = "/api/media/audio/stream"
RATE_IN = 24000          # 鸭子音频流采样率
RATE_ASR = 16000         # Vosk 要求
MODEL_DIR = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "vosk-model-small-cn-0.22")
WAKE_WORDS = ("小鸭小鸭", "小鸭小鸭。")
WAKE_WINDOW_S = 8.0


# ---------------------------------------------------------------- duck 控制

class Duck:
    def __init__(self, host=DUCK_HOST, port=DUCK_PORT, timeout=4.0):
        self.base = "http://%s:%d" % (host, port)
        self.timeout = timeout

    def _req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if data else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            raw = r.read().decode("utf-8", "replace")
        return json.loads(raw) if raw else {}

    def status(self):
        return self._req("GET", "/api/status")

    def mode(self, m):
        return self._req("POST", "/api/mode", {"mode": m})

    def command(self, twist=None, head=None, mouth=None):
        body = {}
        if twist: body["twist"] = [max(-0.2, min(0.2, twist[0])),
                                   max(-0.3, min(0.3, twist[1])),
                                   max(-1.0, min(1.0, twist[2]))]
        if head:  body["head"] = [max(-1.0, min(1.0, v)) for v in head]
        if mouth is not None: body["mouth"] = max(0.0, min(30.0, mouth))
        return self._req("POST", "/api/command", body)

    def sitstand(self, action):
        return self._req("POST", "/api/sitstand", {"action": action})

    def walk(self, vx=0.0, vy=0.0, wz=0.0, seconds=1.0, hz=20.0):
        self.mode("policy")
        end = time.monotonic() + seconds
        n = 0
        try:
            while time.monotonic() < end:
                self.command(twist=[vx, vy, wz]); n += 1
                time.sleep(1.0 / hz)
        finally:
            try: self.command(twist=[0, 0, 0])
            except Exception: pass
        return {"sent": n}


# ---------------------------------------------------------------- 意图表

def duck_action(fn):
    """标记成鸭子动作的意图处理函数。"""
    fn._duck = True
    return fn


@duck_action
def _sit(d, m):    return d.sitstand("sit")
@duck_action
def _stand(d, m):  return d.sitstand("stand")
@duck_action
def _stop(d, m):   return d.command(twist=[0, 0, 0])
@duck_action
def _fwd(d, m):    return d.walk(vx=0.06, seconds=1.2)
@duck_action
def _back(d, m):   return d.walk(vx=-0.05, seconds=1.0)
@duck_action
def _left(d, m):   return d.walk(wz=0.4, seconds=1.0)
@duck_action
def _right(d, m):  return d.walk(wz=-0.4, seconds=1.0)
@duck_action
def _spin(d, m):   return d.walk(wz=0.6, seconds=2.0)
@duck_action
def _mouth_open(d, m):  return d.command(mouth=15)
@duck_action
def _mouth_close(d, m): return d.command(mouth=0)
@duck_action
def _nod(d, m):
    d.command(head=[0.35, 0, 0, 0]); time.sleep(0.4); d.command(head=[-0.25, 0, 0, 0])
    time.sleep(0.4); return d.command(head=[0, 0, 0, 0])
@duck_action
def _shake(d, m):
    d.command(head=[0, 0, 0.35, 0]); time.sleep(0.4); d.command(head=[0, 0, -0.35, 0])
    time.sleep(0.4); return d.command(head=[0, 0, 0, 0])


INTENTS = [
    ("stop",   ("停下", "停止", "别动", "刹车"), _stop),
    ("sit",    ("坐下", "坐好", "趴下"), _sit),
    ("stand",  ("站起来", "起立", "起身", "站立"), _stand),
    ("back",   ("后退", "退后"), _back),
    ("fwd",    ("前进", "向前", "往前走", "走路"), _fwd),
    ("left",   ("左转", "向左", "往左"), _left),
    ("right",  ("右转", "向右", "往右"), _right),
    ("spin",   ("转圈", "转个圈", "转一圈"), _spin),
    ("mouth_open",  ("张嘴", "开口", "打开嘴", "嘴巴张"), _mouth_open),
    ("mouth_close", ("闭嘴", "合上", "闭上嘴"), _mouth_close),
    ("nod",    ("点头", "点个头"), _nod),
    ("shake",  ("摇头", "摇个头"), _shake),
]


FILLERS = ("一下", "个", "吧", "呀", "啊", "呢", "帮我", "麻烦", "请", "小鸭小鸭", "小鸭")


def normalize(text):
    t = re.sub(r"[\s，。、！？,.!?]", "", text or "")
    for f in FILLERS:
        t = t.replace(f, "")
    return t


def match_intent(text, extra=None):
    t = normalize(text)
    for name, keys, fn in INTENTS:
        for k in keys:
            if k in t:
                return name, fn, "duck"
    for item in (extra or []):
        for k in item.get("keywords", []):
            if normalize(k) in t:
                return item.get("name", "extra"), item, item.get("type", "http")
    return None, None, None


# ---------------------------------------------------------------- 外部设备

def call_http(item):
    url = item["url"]
    method = item.get("method", "POST").upper()
    body = item.get("body")
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=item.get("timeout", 5)) as r:
        return r.status, r.read(200).decode("utf-8", "replace")


# ---------------------------------------------------------------- 音频

def open_stream(host=DUCK_HOST, port=DUCK_PORT):
    req = urllib.request.Request("http://%s:%d%s" % (host, port, STREAM_PATH),
                                 headers={"X-Device-Test": "1"})
    return urllib.request.urlopen(req, timeout=10)


def resample(x, src=RATE_IN, dst=RATE_ASR):
    if src == dst or len(x) == 0:
        return x
    n = int(round(len(x) * dst / src))
    xi = np.linspace(0, len(x) - 1, n)
    return np.interp(xi, np.arange(len(x)), x).astype(np.int16)


def frame_rms(x, frame=720):
    if len(x) < frame:
        return np.array([0.0])
    k = len(x) // frame
    f = x[:k * frame].astype(np.float32).reshape(k, frame)
    return np.sqrt((f ** 2).mean(axis=1))


def capture_utterance(stream, max_s=8.0, start_timeout=15.0, on_level=None):
    """从实时流里用能量 VAD 切出一句话，返回 int16 numpy。"""
    buf = np.zeros(0, dtype=np.int16)
    t_start = time.time()
    speaking = False
    quiet = 0
    noise = 300.0
    started_at = None
    while True:
        raw = stream.read(9600)          # ~0.2s @24k
        if not raw:
            break
        chunk = np.frombuffer(raw, dtype=np.int16)
        buf = np.concatenate([buf, chunk])
        rms = np.sqrt(np.mean(chunk.astype(np.float32) ** 2))
        if on_level: on_level(rms)
        thr = max(350.0, noise * 3.0)
        if not speaking:
            noise = 0.9 * noise + 0.1 * min(rms, 5000)
            if rms > thr:
                speaking = True; started_at = time.time()
                buf = buf[-int(RATE_IN * 0.4):]
            elif time.time() - t_start > start_timeout:
                return None
        else:
            quiet = 0 if rms > thr else quiet + 1
            dur = time.time() - started_at
            if quiet >= 4 or dur > max_s:      # 0.8s 静音 或 超时
                keep = int(RATE_IN * max(0.3, min(dur, max_s)))
                return buf[-keep:] if len(buf) > keep else buf
    return None


def recognize(model, pcm16k, words_json=None):
    from vosk import KaldiRecognizer
    rec = KaldiRecognizer(model, RATE_ASR) if not words_json else KaldiRecognizer(model, RATE_ASR, words_json)
    rec.AcceptWaveform(pcm16k.tobytes())
    out = json.loads(rec.FinalResult())
    return (out.get("text") or "").strip()


# ---------------------------------------------------------------- 主流程

def load_extra(path):
    if not path:
        return []
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else data.get("actions", [])


def execute(name, handler, kind, duck, dry):
    if dry or handler is None:
        print("[dry] intent=%s (未执行)" % name)
        return
    if kind == "duck":
        print("[exec] %s -> duck" % name)
        print("        ->", handler(duck, None))
    else:
        print("[exec] %s -> %s %s" % (name, handler.get("method", "POST"), handler.get("url")))
        print("        ->", call_http(handler))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--duck", default=DUCK_HOST)
    ap.add_argument("--port", type=int, default=DUCK_PORT)
    ap.add_argument("--model", default=MODEL_DIR)
    ap.add_argument("--actions", help="额外设备动作 JSON")
    ap.add_argument("--transcript", help="跳过录音，直接给一段文本测试意图")
    ap.add_argument("--wav", help="识别 wav 文件")
    ap.add_argument("--once", action="store_true", help="抓一句就退出")
    ap.add_argument("--listen", action="store_true", help="常驻监听")
    ap.add_argument("--require-wake", action="store_true", help="需要先喊「小鸭小鸭」")
    ap.add_argument("--dry", action="store_true", help="只识别不执行")
    ap.add_argument("--seconds", type=float, default=8.0)
    args = ap.parse_args(argv)

    extra = load_extra(args.actions)
    duck = Duck(args.duck, args.port)

    if args.transcript:
        name, handler, kind = match_intent(args.transcript, extra)
        print("transcript: %s" % args.transcript)
        if name is None:
            print("[miss] 没有匹配到任何意图")
            return 1
        execute(name, handler, kind, duck, args.dry)
        return 0

    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    if not os.path.isdir(args.model):
        print("模型目录不存在: %s" % args.model, file=sys.stderr); return 2
    print("加载模型 %s" % args.model, flush=True)
    model = Model(args.model)
    print("模型就绪", flush=True)

    if args.wav:
        with wave.open(args.wav, "rb") as w:
            rate = w.getframerate(); ch = w.getnchannels(); sw = w.getsampwidth()
            data = w.readframes(w.getnframes())
        x = np.frombuffer(data, dtype=np.int16)
        if ch > 1: x = x.reshape(-1, ch)[:, 0]
        text = recognize(model, resample(x, rate, RATE_ASR))
        print("text: %s" % text)
        name, handler, kind = match_intent(text, extra)
        print("intent: %s" % name)
        if handler is not None: execute(name, handler, kind, duck, args.dry)
        return 0

    stream = open_stream(args.duck, args.port)
    print("已连上音频流", flush=True)
    wake_until = 0.0
    rounds = 0
    try:
        while True:
            pcm = capture_utterance(stream, max_s=args.seconds)
            if pcm is None:
                print("... 没听到说话，继续监听", flush=True)
                if not args.listen: return 1
                continue
            text = recognize(model, resample(pcm))
            if not text:
                if not args.listen: print("(识别为空)"); return 1
                continue
            print("听到: %s" % text, flush=True)
            t = normalize(text)
            if any(w in t for w in ("小鸭小鸭", "小鸭小鸭")):
                wake_until = time.time() + WAKE_WINDOW_S
                t = t.replace("小鸭小鸭", "")
                print("  唤醒命中", flush=True)
            elif args.require_wake and time.time() > wake_until:
                print("  (未唤醒，忽略)", flush=True)
                if not args.listen: return 1
                continue
            name, handler, kind = match_intent(t, extra)
            if name is None:
                print("  没有匹配的命令", flush=True)
                if not args.listen: return 1
                continue
            execute(name, handler, kind, duck, args.dry)
            rounds += 1
            if not args.listen:
                return 0
    except KeyboardInterrupt:
        print("退出"); return 0
    finally:
        try: stream.close()
        except Exception: pass


if __name__ == "__main__":
    sys.exit(main())