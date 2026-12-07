#!/usr/bin/env python3
"""鸭子麦克风 -> 连续监听 + VAD 自动切句 + 唤醒词门控

设计要点：
  - 连续取流，按 100ms 块算 RMS，自适应噪声底 + 双门限切句
  - 每个语音段单独送 SenseVoice 识别（背景闲聊会成句但不会触发动作）
  - 只有句子里出现唤醒词（小鸭/小鸭小鸭）才匹配意图并执行（--act）
  - 时间戳 + 每段文本全部打印，便于事后取证

用法：
  python3 asr_listen.py --seconds 45 --act
  python3 asr_listen.py --seconds 30            # 只听不做
"""

import os
import argparse
import collections
import json
import re
import subprocess
import sys
import time
import urllib.request

import numpy as np
from scipy.signal import resample_poly
import sherpa_onnx

SRC_RATE = 24000
ASR_RATE = 16000
BLOCK = 2400                  # 100ms @24k
MODEL_DIR = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17")
MODEL = MODEL_DIR + "/model.int8.onnx"
TOKENS = MODEL_DIR + "/tokens.txt"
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


def normalize(t):
    return re.sub(r"[\s，。、！？,.!?:;；：\"'“”‘’]", "", t or "")


def match_intent(text):
    n = normalize(text)
    out = []
    for keys, intent, label in COMMANDS:
        for k in keys:
            if normalize(k) and normalize(k) in n:
                out.append([intent, label, k])
                break
    return out


def has_wake(text):
    n = normalize(text)
    return ("小鸭" in n)


def dispatch(host, intent):
    if intent in ("light_on", "light_off"):
        return {"ok": False, "reason": "目标设备未配置"}
    args = ACTIONS.get(intent)
    if not args:
        return {"ok": False, "reason": "无动作"}
    if intent in MOTION:
        subprocess.run([sys.executable, DUKCTL, "--host", host, "mode", "policy"],
                       capture_output=True, timeout=15)
    r = subprocess.run([sys.executable, DUKCTL, "--host", host] + args,
                       capture_output=True, text=True, timeout=30)
    return {"ok": r.returncode == 0, "out": r.stdout.strip(), "err": r.stderr.strip()}


class VAD:
    """能量双门限切句：噪声底自适应，连续语音 >=2 块起，静音 600ms 收。"""

    def __init__(self):
        self.noise = collections.deque(maxlen=200)
        self.buf = bytearray()
        self.active = False
        self.silence = 0
        self.speech_blocks = 0

    def push(self, block):
        pcm = np.frombuffer(block, dtype="<i2").astype(np.float32)
        rms = float(np.sqrt(np.mean(pcm ** 2))) if pcm.size else 0.0
        if not self.active:
            self.noise.append(rms)
            floor = float(np.median(self.noise)) if self.noise else 0.0
            thr = max(floor * 2.5, 350.0)
            if rms > thr:
                self.speech_blocks += 1
                self.buf += block
                if self.speech_blocks >= 2:
                    self.active = True
                    self.silence = 0
            else:
                self.speech_blocks = 0
                if len(self.buf) > SRC_RATE * 2 * 0.3:
                    self.buf.clear()      # 丢弃孤立噪声尖峰
        else:
            self.buf += block
            if rms < max(float(np.median(self.noise)) * 1.8, 300.0):
                self.silence += 1
            else:
                self.silence = 0
            if self.silence >= 6:          # 600ms 静音收句
                out = bytes(self.buf)
                self.buf = bytearray()
                self.active = False
                self.speech_blocks = 0
                return out
            if len(self.buf) > SRC_RATE * 2 * 8:   # 单句上限 8s
                out = bytes(self.buf)
                self.buf = bytearray()
                self.active = False
                self.speech_blocks = 0
                return out
        return None

    def flush(self):
        if self.active and len(self.buf) > SRC_RATE:
            out = bytes(self.buf)
            self.buf = bytearray()
            self.active = False
            return out
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("DUCK_HOST", "172.20.10.6"))
    ap.add_argument("--seconds", type=float, default=45.0)
    ap.add_argument("--act", action="store_true")
    ap.add_argument("--threads", type=int, default=2)
    args = ap.parse_args()

    rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=MODEL, tokens=TOKENS, num_threads=args.threads, use_itn=True, debug=False)
    vad = VAD()
    url = "http://%s/api/media/audio/stream" % args.host
    req = urllib.request.Request(url, headers={"X-Device-Test": "1"})
    resp = urllib.request.urlopen(req, timeout=10)

    t0 = time.time()
    segs = 0
    actions = []
    print("[listen] 窗口 %.0fs 已开启，请说：小鸭小鸭 + 指令" % args.seconds,
          file=sys.stderr, flush=True)
    try:
        while time.time() - t0 < args.seconds:
            block = resp.read(BLOCK)
            if not block:
                break
            seg = vad.push(block)
            if not seg:
                continue
            segs += 1
            pcm = np.frombuffer(seg, dtype="<i2").astype(np.float32) / 32768.0
            f = resample_poly(pcm, ASR_RATE, SRC_RATE).astype(np.float32)
            st = rec.create_stream()
            st.accept_waveform(ASR_RATE, f)
            rec.decode_stream(st)
            text = st.result.text.strip()
            if not text:
                continue
            intents = match_intent(text)
            wake = has_wake(text)
            line = {"t": round(time.time() - t0, 1), "text": text,
                    "wake": wake, "intents": [i[0] for i in intents]}
            if wake and args.act:
                for it in intents:
                    if it[0] == "wake":
                        continue
                    line.setdefault("actions", []).append(
                        {"intent": it[0], "result": dispatch(args.host, it[0])})
                    actions.append(it[0])
            print(json.dumps(line, ensure_ascii=False), flush=True)
    finally:
        try:
            resp.close()
        except Exception:
            pass
        tail = vad.flush()
        if tail:
            pcm = np.frombuffer(tail, dtype="<i2").astype(np.float32) / 32768.0
            f = resample_poly(pcm, ASR_RATE, SRC_RATE).astype(np.float32)
            st = rec.create_stream()
            st.accept_waveform(ASR_RATE, f)
            rec.decode_stream(st)
            print(json.dumps({"t": round(time.time() - t0, 1), "text": st.result.text.strip(),
                              "tail": True}, ensure_ascii=False), flush=True)

    print(json.dumps({"segments": segs, "actions": actions}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())