#!/usr/bin/env python3
"""笔记本：从狗拉取 PCM(16k mono int16) → vosk 识别 → POST 给狗对话层执行。
前提：ssh -N -L 18768:127.0.0.1:8768 dog （狗上跑 dog_mic_stream.py 8768）
用法:
  python voice_asr.py --model vosk-model-cn --host 127.0.0.1 --port 18768 --dog http://127.0.0.1:18767
  python voice_asr.py --wav test.wav            # 离线 wav 测试
"""
import argparse
import json
import os
import socket
import sys
import time
import urllib.request

import vosk


def post_dog(dog_url, text):
    data = json.dumps({"text": text}, ensure_ascii=False).encode()
    req = urllib.request.Request(dog_url + "/api/chat", data=data,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode())


def find_model():
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [
        os.path.join(here, "vosk-model-cn"),
        os.path.join(os.path.dirname(os.path.dirname(here)), "vosk-model-cn"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(here))), "vosk-model-cn"),
        os.path.join(os.getcwd(), "vosk-model-cn"),
        os.path.join(here, "vosk-model-small-cn-0.22"),
    ]
    for c in cands:
        if os.path.isdir(c):
            return c
    return cands[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=find_model())
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18768)
    ap.add_argument("--dog", default="http://127.0.0.1:18767")
    ap.add_argument("--wav", default=None)
    ap.add_argument("--no-exec", action="store_true")
    ap.add_argument("--min-len", type=int, default=2)
    ap.add_argument("--gain", type=float, default=1.0)
    args = ap.parse_args()

    if not os.path.isdir(args.model):
        sys.exit(f"模型目录不存在: {args.model}")

    vosk.SetLogLevel(-1)
    model = vosk.Model(args.model)

    def on_final(text):
        text = (text or "").strip()
        if len(text.replace(" ", "")) < args.min_len:
            return
        print(f"[asr] 听到: {text}", flush=True)
        if args.no_exec:
            return
        try:
            resp = post_dog(args.dog, text)
            print(f"[dog] {json.dumps(resp, ensure_ascii=False)[:300]}", flush=True)
        except Exception as e:
            print(f"[dog] 发送失败: {e}", flush=True)

    if args.wav:
        import wave
        rec = vosk.KaldiRecognizer(model, 16000)
        wf = wave.open(args.wav, "rb")
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            sys.exit("wav 需要 16bit 单声道")
        while True:
            chunk = wf.readframes(4000)
            if not chunk:
                break
            if rec.AcceptWaveform(chunk):
                on_final(json.loads(rec.Result()).get("text", ""))
        on_final(json.loads(rec.FinalResult()).get("text", ""))
        return

    rec = vosk.KaldiRecognizer(model, 16000)
    while True:
        try:
            s = socket.create_connection((args.host, args.port), 5)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            print(f"[asr] 已连接麦克风流 {args.host}:{args.port}", flush=True)
        except OSError as e:
            print(f"[asr] 连接失败({e})，2s 后重试", flush=True)
            time.sleep(2)
            continue
        rec = vosk.KaldiRecognizer(model, 16000)
        try:
            while True:
                data = s.recv(16384)
                if not data:
                    break
                if rec.AcceptWaveform(data):
                    on_final(json.loads(rec.Result()).get("text", ""))
                else:
                    partial = json.loads(rec.PartialResult()).get("partial", "")
                    if partial:
                        print(f"[asr~] {partial}", flush=True)
        except OSError as e:
            print(f"[asr] 流断开: {e}", flush=True)
        finally:
            on_final(json.loads(rec.FinalResult()).get("text", ""))
            try:
                s.close()
            except Exception:
                pass
        time.sleep(1)


if __name__ == "__main__":
    main()
