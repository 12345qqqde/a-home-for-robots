#!/usr/bin/env python3
"""鸭子麦克风 -> S100 SenseVoice 中文识别 + 意图下发

引擎：sherpa-onnx 2.0.3 + SenseVoice (int8, 中英日韩粤)
链路：鸭子 /api/media/audio/stream (24k S16 mono) -> 16k float32 -> SenseVoice -> 意图 -> 可选执行

用法：
  python3 asr_sense.py --seconds 8
  python3 asr_sense.py --file /tmp/cap_speech.wav
  python3 asr_sense.py --seconds 8 --act
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import wave

import numpy as np
from scipy.signal import resample_poly
import sherpa_onnx

SRC_RATE = 24000
ASR_RATE = 16000
CHUNK = 4800
MODEL_DIR = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17")
MODEL = os.path.join(MODEL_DIR, "model.int8.onnx")
TOKENS = os.path.join(MODEL_DIR, "tokens.txt")
DUKCTL = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "duckctl.py")

COMMANDS = [
    (("小鸭小鸭", "小鸭"), "wake", "唤醒"),
    (("前进", "往前走", "向前走"), "forward", "前进"),
    (("后退", "往后", "向后", "退后"), "back", "后退"),
    (("左转", "向左"), "turn_left", "左转"),
    (("右转", "向右"), "turn_right", "右转"),
    (("停下", "停止", "别动"), "stop", "停止"),
    (("坐下", "趴下"), "sit", "坐下"),
    (("站起", "站起来", "起立"), "stand", "站起"),
    (("开灯",), "light_on", "开灯"),
    (("关灯",), "light_off", "关灯"),
]

ACTIONS = {
    "forward":    ["walk", "--vx", "0.06", "--duration", "1.0"],
    "back":       ["walk", "--vx", "-0.06", "--duration", "1.0"],
    "turn_left":  ["walk", "--wz", "0.4", "--duration", "1.0"],
    "turn_right": ["walk", "--wz", "-0.4", "--duration", "1.0"],
    "stop":       ["stop"],
    "sit":        ["sitstand", "sit"],
    "stand":      ["sitstand", "stand"],
}
MOTION = ("forward", "back", "turn_left", "turn_right")


def normalize(text):
    return re.sub(r"[\s，。、！？,.!?:;；：\"'“”‘’]", "", text or "")


def match_intent(text):
    norm = normalize(text)
    hits = []
    for keys, intent, label in COMMANDS:
        for k in keys:
            if normalize(k) and normalize(k) in norm:
                hits.append([intent, label, k])
                break
    return hits


def wake_ok(text):
    norm = normalize(text)
    return any(normalize(k) in norm for k in ("小鸭小鸭", "小鸭"))


def iter_pcm(host, seconds, timeout=10.0):
    url = "http://%s/api/media/audio/stream" % host
    req = urllib.request.Request(url, headers={"X-Device-Test": "1"})
    want = int(SRC_RATE * seconds) * 2
    got = 0
    tail = b""
    resp = urllib.request.urlopen(req, timeout=timeout)
    try:
        while got < want:
            block = resp.read(min(CHUNK, (want - got) // 2 * 2 or CHUNK))
            if not block:
                break
            if tail:
                block = tail + block
            if len(block) % 2:
                tail = block[-1:]
                block = block[:-1]
            else:
                tail = b""
            if block:
                got += len(block)
                yield block
    finally:
        resp.close()


def make_recognizer(threads=2):
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=MODEL, tokens=TOKENS, num_threads=threads, use_itn=True, debug=False)


def recognize(rec, pcm16k):
    stream = rec.create_stream()
    stream.accept_waveform(ASR_RATE, pcm16k)
    rec.decode_stream(stream)
    return stream.result.text.strip()


def to_float16k(pcm_int16, src_rate=SRC_RATE):
    x = pcm_int16.astype(np.float32) / 32768.0
    if src_rate != ASR_RATE:
        x = resample_poly(x, ASR_RATE, src_rate).astype(np.float32)
    return x


def blocks_from_wav(path):
    with wave.open(path, "rb") as w:
        ch, rate = w.getnchannels(), w.getframerate()
        data = w.readframes(w.getnframes())
    pcm = np.frombuffer(data, dtype="<i2")
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype("<i2")
    return pcm, rate


def dispatch(host, intent):
    if intent in ("light_on", "light_off"):
        return {"ok": False, "reason": "目标设备未配置"}
    args = ACTIONS.get(intent)
    if not args:
        return {"ok": False, "reason": "该意图无可执行动作"}
    if intent in MOTION:
        subprocess.run([sys.executable, DUKCTL, "--host", host, "mode", "policy"],
                       capture_output=True, timeout=15)
    r = subprocess.run([sys.executable, DUKCTL, "--host", host] + args,
                       capture_output=True, text=True, timeout=30)
    return {"ok": r.returncode == 0, "out": r.stdout.strip(), "err": r.stderr.strip()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("DUCK_HOST", "172.20.10.6"))
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--file", default="")
    ap.add_argument("--save", default="")
    ap.add_argument("--act", action="store_true")
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    rec = make_recognizer(args.threads)
    t_load = time.time() - t0

    if args.file:
        pcm, rate = blocks_from_wav(args.file)
    else:
        if not args.quiet:
            print("[asr] 取流 %.0fs ..." % args.seconds, file=sys.stderr, flush=True)
        raw = b"".join(iter_pcm(args.host, args.seconds))
        pcm = np.frombuffer(raw, dtype="<i2")
        rate = SRC_RATE
        if args.save and raw:
            with wave.open(args.save, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
                w.writeframes(raw)
            print("[asr] 已保存 %s" % args.save, file=sys.stderr)

    t1 = time.time()
    text = recognize(rec, to_float16k(pcm, rate))
    t_asr = time.time() - t1

    peak = int(np.abs(pcm).max()) if pcm.size else 0
    rms = float(np.sqrt(np.mean(pcm.astype(np.float64) ** 2))) if pcm.size else 0.0
    intents = match_intent(text)
    result = {
        "text": text,
        "normalized": normalize(text),
        "wake_ok": wake_ok(text),
        "intents": intents,
        "duration_s": round(pcm.size / float(rate), 2),
        "peak": peak,
        "rms": round(rms, 1),
        "model_load_s": round(t_load, 2),
        "asr_s": round(t_asr, 2),
        "rtf": round(t_asr / (pcm.size / float(rate)), 3) if pcm.size else None,
    }
    if args.act:
        acts = []
        for it in intents:
            if it[0] == "wake":
                continue
            acts.append({"intent": it[0], "result": dispatch(args.host, it[0])})
        result["actions"] = acts
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())