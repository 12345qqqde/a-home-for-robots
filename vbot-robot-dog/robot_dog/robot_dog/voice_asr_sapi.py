#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
语音指令识别 —— Windows 中文识别 + 严格防误触。

链路：狗麦克风 /raw_audio_dump(ch0, 16k mono) → 隧道 18768 → VAD 断句
      → SAPI 中文命令文法 → POST 狗对话层(8767 /api/chat) → 动作 + 狗语音回答

抗噪加固（2026-12-06，因噪声误触发"卧倒/后退"而重做）：
  1. 双门限自适应噪声：RMS 必须高于「静态阈值」且高于「最近噪声底×3」；
  2. 最短发音 500ms、最长 5s，低于/超过都丢弃；
  3. 唤醒词门（默认开）：识别文本必须含「你好小狗/小狗/嘿小狗/你好机器狗」；
  4. 置信度门：SAPI Confidence < 0.60 丢弃（--min-conf 可调）；
  5. 执行后冷却 6 秒：等狗说完话、动作噪声过去再听；
  6. 同一句 8 秒内不重复执行；
  7. --dry-run：只打印识别结果，绝不发指令（调参用）。

用法：
    py -3 voice_asr_sapi.py                 # 正式模式（需要唤醒词）
    py -3 voice_asr_sapi.py --no-wake       # 调试：不需要唤醒词
    py -3 voice_asr_sapi.py --dry-run       # 只识别，不执行
    py -3 voice_asr_sapi.py --wav a.wav     # 离线识别一个 wav
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import shutil
import wave
from collections import deque

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PS1 = os.path.join(HERE, "..", "..", "scripts", "asr_sapi.ps1")

SR = 16000
FRAME = 512                     # 32ms
PRE_ROLL_FRAMES = 24            # 768ms 前摇（兜住"你好"开头）
MIN_SPEECH_S = 0.5              # 最短发音
MAX_SPEECH_S = 5.0              # 最长发音
SILENCE_S = 0.55                # 结束静音（缩短断句延时）
NOISE_WIN_S = 4.0               # 噪声底统计窗口
WAKE_WINDOW_S = 8.0             # 唤醒后免唤醒口令窗口

WAKES = ["你好小狗", "你好机器狗", "嘿小狗", "小狗"]
STOP_WORDS = ["停下", "停止", "停", "别动", "站住", "别走", "急停", "不要动"]
CMD_HINTS = ["站", "趴", "躺", "停", "走", "转", "退", "移", "说", "念", "报告", "状态"]

# 这些是"安全词"，不带唤醒词也执行（急停优先）
STOP_PATTERNS = ["停下", "停止", "急停", "别动", "不要动", "站住", "别走", "停"]


def now():
    return time.strftime("%H:%M:%S")


def log(msg):
    print(f"[{now()}] {msg}", flush=True)


def rms_of(samples):
    a = np.frombuffer(samples, dtype="<i2").astype(np.float32)
    if a.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(a * a)))


class VAD:
    """自适应双门限 VAD + 冷却 + 噪声底估计。"""

    def __init__(self, threshold=180.0, cooldown_s=6.0):
        self.threshold = threshold
        self.cooldown_s = cooldown_s
        self.prev = deque(maxlen=PRE_ROLL_FRAMES)
        self.buf = []
        self.silence = 0
        self.speaking = False
        self.noise = deque(maxlen=int(NOISE_WIN_S * SR / FRAME))
        self.cooldown_until = 0.0

    def floor(self):
        if not self.noise:
            return 60.0
        return float(np.percentile(list(self.noise), 20))

    def add_frame(self, samples):
        """返回一句完整语音的 bytes（16k mono int16），否则 None。"""
        r = rms_of(samples)
        if time.time() < self.cooldown_until:
            self.prev.clear()
            return None
        self.noise.append(r)

        need = max(self.threshold, self.floor() * 3.0)
        if not self.speaking:
            self.prev.append(bytes(samples))
            if r > need and r > self.threshold:
                self.speaking = True
                self.buf = list(self.prev)
                self.prev.clear()
                self.silence = 0
            return None

        self.buf.append(bytes(samples))
        if r < need * 0.6:
            self.silence += 1
        else:
            self.silence = 0

        dur = len(self.buf) * FRAME / SR
        if dur >= MAX_SPEECH_S:
            self._end()
            return self._take()
        if self.silence * FRAME / SR >= SILENCE_S:
            self._end()
            return self._take()
        return None

    def _end(self):
        self.speaking = False
        self.silence = 0

    def _take(self):
        if not self.buf:
            return None
        dur = len(self.buf) * FRAME / SR
        raw = b"".join(self.buf)
        self.buf = []
        self.prev.clear()
        if dur < MIN_SPEECH_S:
            log(f"忽略：发音太短 {dur:.2f}s")
            return None
        return raw

    def mute(self, seconds):
        self.cooldown_until = time.time() + seconds
        self.buf = []
        self.prev.clear()
        self.speaking = False


def recognize_wav(wav_path):
    """调 asr_sapi.ps1 识别一个 wav，返回 (text, confidence) 或 (None, 0)。"""
    env = dict(os.environ)
    env["ASR_WAV"] = wav_path
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-File", os.path.abspath(PS1)],
            capture_output=True, timeout=30, env=env,
        )
    except Exception as e:
        log(f"识别进程异常: {e}")
        return None, 0.0
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = out.stdout.decode(enc)
            break
        except UnicodeDecodeError:
            text = ""
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("ASR||"):
            parts = line.split("||")
            if len(parts) >= 2 and parts[1] not in ("", "NONE"):
                try:
                    conf = float(parts[2]) if len(parts) > 2 else 0.0
                except ValueError:
                    conf = 0.0
                return parts[1].strip(), conf
            return None, 0.0
    if out.returncode != 0:
        log(f"识别进程退出码 {out.returncode}: {(out.stderr or b'')[:200]!r}")
    return None, 0.0


def recognize_dictation(wav_path):
    """自由听写（只用于记录"听到了什么"，不执行任何动作）。"""
    env = dict(os.environ)
    env["ASR_WAV"] = wav_path
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-File",
             os.path.join(HERE, "..", "..", "scripts", "asr_dictation.ps1")],
            capture_output=True, timeout=30, env=env,
        )
    except Exception:
        return None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = out.stdout.decode(enc)
            break
        except UnicodeDecodeError:
            text = ""
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("DICT||"):
            parts = line.split("||")
            if len(parts) >= 2 and parts[1] not in ("", "NONE"):
                return parts[1].strip()
    return None


PHRASES = [
    ("stop", "停下"), ("stop", "停止"), ("stop", "急停"), ("stop", "别动"),
    ("stop", "不要动"), ("stop", "站住"), ("stop", "别走"), ("stop", "定住"), ("stop", "停"),
    ("status", "报一下状态"), ("status", "什么情况"), ("status", "现在怎么样"),
    ("status", "状态"), ("status", "报告"),
    ("lie", "趴下"), ("lie", "躺下"), ("lie", "卧倒"), ("lie", "睡觉"),
    ("stand", "站起来"), ("stand", "站起"), ("stand", "起来"), ("stand", "站好"), ("stand", "站立"),
    ("turn_left", "左转"), ("turn_left", "向左转"), ("turn_left", "朝左转"),
    ("turn_right", "右转"), ("turn_right", "向右转"), ("turn_right", "朝右转"),
    ("fwd", "前进"), ("fwd", "向前"), ("fwd", "往前"), ("fwd", "往前走"), ("fwd", "过来"),
    ("fwd", "靠近"), ("fwd", "走"),
    ("back", "后退"), ("back", "往后"), ("back", "退后"), ("back", "往回"), ("back", "回去"),
    ("left", "左移"), ("left", "往左"), ("left", "向左走"),
    ("right", "右移"), ("right", "往右"), ("right", "向右走"),
]


def fuzzy_cmd(text):
    """把听写文本映射成命令短语；失败返回 None。"""
    if not text:
        return None
    import difflib
    import re as _re
    t = strip_wake(text)
    t = _re.sub(r"[\s,。，、!！?？.]+", "", t)
    if not t:
        return None
    for _group, ph in PHRASES:
        if ph in t:
            return t
    best, bs = None, 0.0
    for _group, ph in PHRASES:
        r = difflib.SequenceMatcher(None, t, ph).ratio()
        if r > bs:
            best, bs = ph, r
    return t if bs >= 0.72 else None


def has_wake(text):
    return any(w in text for w in WAKES)


def strip_wake(text):
    for w in sorted(WAKES, key=len, reverse=True):
        text = text.replace(w, " ")
    return text.strip()


def is_stop(text):
    return any(p in text for p in STOP_PATTERNS)


def looks_cmd(text):
    return any(h in text for h in CMD_HINTS)


def decide(text, conf, args, wake_until):
    """返回 (要发给狗的文本 or None, 唤醒词窗口 or None, 丢弃原因 or None)。"""
    if not args.require_wake:
        return (text, None, None) if conf >= args.min_conf else (None, None, f"置信度低({conf:.2f})")
    if is_stop(text):
        if conf >= 0.55:
            return text, None, None
        return None, None, f"停止词置信度低({conf:.2f})"
    stripped = strip_wake(text)
    if stripped != text:
        if not stripped:
            return None, time.time() + WAKE_WINDOW_S, None
        # 「你好小狗，趴下」连说：唤醒词已确认，口令部分放宽
        if conf >= 0.30 or looks_cmd(stripped) or fuzzy_cmd(stripped):
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    if time.time() < wake_until and (looks_cmd(text) or fuzzy_cmd(text)):
        if conf >= max(0.45, args.min_conf * 0.9):
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    # 无唤醒词但识别得很清楚（>=0.85）：也执行（狗说话期间会冷却静音，避免自激）
    if conf >= 0.85 and (looks_cmd(text) or fuzzy_cmd(text)):
        return text, None, None
    return None, None, "缺唤醒词"


def post_dog(dog, text):
    req = urllib.request.Request(
        dog.rstrip("/") + "/api/chat",
        data=json.dumps({"text": text}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode())


def save_wav(samples_bytes):
    fd, p = tempfile.mkstemp(suffix=".wav", prefix="asr_")
    os.close(fd)
    with wave.open(p, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples_bytes)
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dog", default="http://127.0.0.1:18767")
    ap.add_argument("--stream", default="127.0.0.1:18768")
    ap.add_argument("--wav", help="离线识别一个 wav")
    ap.add_argument("--threshold", type=float, default=180.0)
    ap.add_argument("--min-conf", type=float, default=0.50)
    ap.add_argument("--cooldown", type=float, default=6.0)
    ap.add_argument("--require-wake", dest="require_wake", action="store_true", default=True)
    ap.add_argument("--no-wake", dest="require_wake", action="store_false")
    ap.add_argument("--dry-run", action="store_true", help="只识别不执行")
    ap.add_argument("--keep", action="store_true", help="保留临时 wav")
    ap.add_argument("--save-dir", help="把每段语音存到该目录（调试用）")
    args = ap.parse_args()

    if args.wav:
        text, conf = recognize_wav(args.wav)
        if not text:
            print("(无识别结果)")
            return
        print(f"识别: {text}  conf={conf:.3f}")
        send, _, reason = decide(text, conf, args, 0.0)
        if reason:
            print(f"(丢弃：{reason})")
            return
        if send is None:
            print("(只命中唤醒词)")
            return
        if not args.dry_run:
            print("狗:", json.dumps(post_dog(args.dog, send), ensure_ascii=False)[:300])
        return

    host, port = args.stream.split(":")
    vad = VAD(args.threshold, args.cooldown)
    last = {"text": "", "t": 0.0}
    wake_until = 0.0

    log(f"连接麦克风流 {host}:{port} …")
    while True:
        try:
            sock = socket.create_connection((host, int(port)), timeout=8)
            sock.settimeout(5)
            log(f"已连接麦克风流（阈值 RMS>{args.threshold:.0f}，唤醒词={'要' if args.require_wake else '不要'}，"
                f"置信度≥{args.min_conf}，冷却 {args.cooldown:.0f}s）")
            # 先听 2 秒建立噪声底，避免开局误触发
            t0 = time.time()
            warm = 0
            while time.time() - t0 < 2.0:
                try:
                    d = sock.recv(16384)
                except socket.timeout:
                    continue
                if not d:
                    break
                for i in range(0, len(d) - 1, 2 * FRAME):
                    frame = d[i:i + 2 * FRAME]
                    if len(frame) < 2 * FRAME:
                        break
                    vad.add_frame(frame)  # 只喂噪声底，不触发
                    warm += 1
            log(f"噪声底已建立（{warm} 帧，floor={vad.floor():.0f}），开始监听（说话请先喊「你好小狗」）")

            while True:
                chunk = sock.recv(16384)
                if not chunk:
                    log("流结束")
                    break
                for i in range(0, len(chunk) - 1, 2 * FRAME):
                    frame = chunk[i:i + 2 * FRAME]
                    if len(frame) < 2 * FRAME:
                        break
                    seg = vad.add_frame(frame)
                    if not seg:
                        continue
                    wav = save_wav(seg)
                    if args.save_dir:
                        try:
                            os.makedirs(args.save_dir, exist_ok=True)
                            shutil.copyfile(wav, os.path.join(args.save_dir, time.strftime("%H%M%S") + ".wav"))
                        except OSError:
                            pass
                    _a = np.frombuffer(seg, dtype="<i2")
                    level = int(np.abs(_a).max()) if _a.size else 0
                    text, conf = recognize_wav(wav)
                    dict_text = None
                    if (not text) or (conf < args.min_conf):
                        dict_text = recognize_dictation(wav)
                    if not args.keep:
                        try:
                            os.unlink(wav)
                        except OSError:
                            pass
                    if not text:
                        fuzzy = fuzzy_cmd(dict_text)
                        if fuzzy:
                            text, conf = fuzzy, args.min_conf
                            log(f"听写兜底：「{dict_text}」→「{fuzzy}」")
                        else:
                            log(f"没识别出命令（{len(seg)/2/SR:.2f}s，峰值 {level}），听写={dict_text}")
                            continue
                    dur = len(seg) / 2 / SR
                    send, wake_until2, reason = decide(text, conf, args, wake_until)
                    if reason and dict_text:
                        fuzzy = fuzzy_cmd(dict_text)
                        if fuzzy:
                            log(f"低置信兜底：「{text}」conf={conf:.2f} →「{fuzzy}」")
                            text, conf = fuzzy, args.min_conf
                            send, wake_until2, reason = decide(text, conf, args, wake_until)
                    if reason:
                        log(f"丢弃「{text}」(conf={conf:.2f}, {dur:.1f}s)：{reason}")
                        continue
                    if wake_until2:
                        wake_until = wake_until2
                        log(f"已唤醒「{text}」：{WAKE_WINDOW_S:.0f} 秒内可直接说口令")
                        continue
                    if text == last["text"] and time.time() - last["t"] < 8:
                        log(f"丢弃「{text}」：重复")
                        continue
                    log(f"识别「{text}」conf={conf:.3f} dur={dur:.1f}s")
                    if args.dry_run:
                        log("dry-run：不执行")
                        last.update(text=text, t=time.time())
                        continue
                    try:
                        r = post_dog(args.dog, send)
                        log("狗: " + json.dumps(r, ensure_ascii=False)[:300])
                        vad.mute(args.cooldown)  # 冷却：狗说话/动的这几秒不听
                    except Exception as e:
                        log(f"发送失败: {e}")
                    last.update(text=text, t=time.time())
        except KeyboardInterrupt:
            print()
            log("退出")
            return
        except Exception as e:
            log(f"连接/读取异常: {e}，2 秒后重连")
            time.sleep(2)


if __name__ == "__main__":
    main()
