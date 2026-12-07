#!/usr/bin/env python3
"""鸭子麦克风 -> S100 本地 vosk 中文识别 + 意图下发

链路：
  GET http://<duck>/api/media/audio/stream   (需 X-Device-Test: 1)
    -> 24000 Hz / S16_LE / mono PCM
    -> 重采样 24000 -> 16000 (2/3)
    -> vosk KaldiRecognizer（默认语法约束到指令词表）
    -> 文本归一化 -> 唤醒词 + 指令匹配 -> 可选下发（--act）

用法：
  python3 asr_stream.py --seconds 8                       # 取流识别（带语法）
  python3 asr_stream.py --file /tmp/cap_speech.wav        # 回放回归测试
  python3 asr_stream.py --file x.wav --free               # 关闭语法，自由识别
  python3 asr_stream.py --seconds 8 --act                 # 识别并执行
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
import vosk

SRC_RATE = 24000          # 鸭子流真实采样率（前端 LivePCM 默认 24000）
ASR_RATE = 16000          # vosk 模型采样率
CHUNK = 4800              # 100ms @24k
MODEL_DIR = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "vosk-model-small-cn-0.22")
DUKCTL = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "duckctl.py")

# 指令表：关键词（归一化后比较） -> (意图, 说明)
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

# 语法约束用的词表：识别结果只会落在这些短语里，小模型的乱猜会被压掉
PHRASES = [
    "小鸭小鸭",
    "小鸭小鸭前进", "小鸭小鸭后退", "小鸭小鸭左转", "小鸭小鸭右转",
    "小鸭小鸭停下", "小鸭小鸭坐下", "小鸭小鸭站起",
    "小鸭小鸭开灯", "小鸭小鸭关灯",
    "前进", "后退", "左转", "右转", "停下", "坐下", "站起", "开灯", "关灯",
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


def wake_ok(text, wake="小鸭小鸭"):
    norm = normalize(text)
    for k in {wake, "小鸭小鸭", "小鸭"}:
        if normalize(k) and normalize(k) in norm:
            return True
    return False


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


def transcribe_blocks(blocks, grammar=True):
    vosk.SetLogLevel(-1)
    model = vosk.Model(MODEL_DIR)
    if grammar:
        rec = vosk.KaldiRecognizer(model, ASR_RATE, json.dumps(PHRASES, ensure_ascii=False))
    else:
        rec = vosk.KaldiRecognizer(model, ASR_RATE)
    raw = bytearray()
    peak = 0
    for block in blocks:
        raw += block
        pcm = np.frombuffer(block, dtype="<i2")
        if pcm.size:
            peak = max(peak, int(np.abs(pcm).max()))
            f = resample_poly(pcm.astype(np.float32), 2, 3)   # 24k -> 16k
            rec.AcceptWaveform(np.clip(f, -32768, 32767).astype("<i2").tobytes())
    text = json.loads(rec.FinalResult()).get("text", "").strip()
    pcm_all = np.frombuffer(bytes(raw), dtype="<i2")
    rms = float(np.sqrt(np.mean(pcm_all.astype(np.float64) ** 2))) if pcm_all.size else 0.0
    return text, int(pcm_all.size), peak, rms, bytes(raw)


def blocks_from_wav(path):
    with wave.open(path, "rb") as w:
        ch, _, rate = w.getnchannels(), w.getsampwidth(), w.getframerate()
        data = w.readframes(w.getnframes())
    pcm = np.frombuffer(data, dtype="<i2")
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype("<i2")
    if rate != SRC_RATE:
        pcm = resample_poly(pcm.astype(np.float32), SRC_RATE, rate)
        pcm = np.clip(pcm, -32768, 32767).astype("<i2")
    yield pcm.tobytes()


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
    ap.add_argument("--wake", default="小鸭小鸭")
    ap.add_argument("--free", action="store_true", help="关闭语法约束")
    ap.add_argument("--act", action="store_true", help="识别后真正下发动作")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    if not os.path.isdir(MODEL_DIR):
        sys.exit("模型不存在: %s" % MODEL_DIR)

    t0 = time.time()
    grammar = not args.free
    if args.file:
        if not args.quiet:
            print("[asr] 回放 %s（语法=%s）..." % (args.file, grammar), file=sys.stderr, flush=True)
        text, samples, peak, rms, raw = transcribe_blocks(blocks_from_wav(args.file), grammar)
    else:
        if not args.quiet:
            print("[asr] 开始取流 %.0fs（语法=%s）..." % (args.seconds, grammar),
                  file=sys.stderr, flush=True)
        blocks = list(iter_pcm(args.host, args.seconds))
        raw_b = b"".join(blocks)
        text, samples, peak, rms, raw = transcribe_blocks(blocks, grammar)
        if args.save and raw_b:
            with wave.open(args.save, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(SRC_RATE)
                w.writeframes(raw_b)
            print("[asr] 已保存 %s" % args.save, file=sys.stderr)

    intents = match_intent(text)
    result = {
        "text": text,
        "normalized": normalize(text),
        "wake_ok": wake_ok(text, args.wake),
        "intents": intents,
        "samples": samples,
        "peak": peak,
        "rms": round(rms, 1),
        "grammar": grammar,
        "elapsed": round(time.time() - t0, 2),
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