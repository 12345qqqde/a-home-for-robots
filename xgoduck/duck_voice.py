#!/usr/bin/env python3
"""鸭子语音公共能力：取流 / 切句 / ASR / LLM / TTS / 播放

设备事实（2026-12-05 实测）：
  - 麦克风流  http://<duck>:9527/api/media/audio/stream  头 X-Device-Test: 1
               24kHz / S16_LE / mono，实测 24078 Hz
  - 上传播放  POST http://<duck>:9528/api/upload  Content-Type: audio/wav
               只认标准 44 字节头的 WAV（ffmpeg 带 LIST 块会被 400 拒绝）
               POST /api/audio/play {"source":"upload","volume":N}
  - 半双工：麦克风流打开时播放返回 400 "Audio is busy" -> 必须轮流
"""

import asyncio
import base64
import json
import os
import struct
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import wave

import numpy as np
from scipy.signal import resample_poly

DUCK = os.environ.get("DUCK_HOST", "172.20.10.6")
SRC_RATE = 24000
ASR_RATE = 16000
ASR_DIR = os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17")

_ENV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def load_env(path=_ENV_PATH):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

# ---------------- 麦克风 ----------------

class MicStream:
    """鸭子麦克风流（24k S16 mono）。用完必须 close，否则扬声器播放会被拒。"""

    def __init__(self, host=DUCK, timeout=15):
        self.url = "http://%s:9527/api/media/audio/stream" % host
        self.timeout = timeout
        self.resp = None

    def open(self):
        req = urllib.request.Request(self.url, headers={"X-Device-Test": "1"})
        self.resp = urllib.request.urlopen(req, timeout=self.timeout)
        return self

    def read(self, nbytes=4800):
        if not self.resp:
            return b""
        try:
            return self.resp.read(nbytes) or b""
        except Exception:
            return b""

    def close(self):
        if self.resp:
            try:
                self.resp.close()
            except Exception:
                pass
            self.resp = None

    def __enter__(self):
        return self.open()

    def __exit__(self, *a):
        self.close()


def rms(block):
    if not block:
        return 0.0
    x = np.frombuffer(block[: len(block) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x))) if x.size else 0.0


def capture_utterance(host=DUCK, max_wait=30.0, silence_ms=550, min_speech_ms=350,
                      start_thresh=0.055, max_utter=8.0, verbose=True):
    """开流等到一句完整话，返回 (pcm24k_bytes, 时长)，超时返回 (None, 0)。

    VAD：自适应噪声底 + 双门限。说话超过 min_speech_ms 才认，静音 silence_ms 结束。
    """
    with MicStream(host) as mic:
        t_open = time.time()
        noise = 0.004
        pre_roll = bytearray()      # 保留 300ms 前导，防止吃字
        utter = bytearray()
        in_speech = False
        speech_ms = 0
        silence = 0
        while time.time() - t_open < max_wait:
            block = mic.read(4800)      # 100ms
            if not block:
                break
            level = rms(block)
            thr = max(start_thresh, noise * 2.5)
            if not in_speech:
                if level > thr:
                    in_speech = True
                    speech_ms = 100
                    utter.extend(pre_roll)
                    utter.extend(block)
                    silence = 0
                else:
                    noise = 0.995 * noise + 0.005 * level
                    pre_roll.extend(block)
                    if len(pre_roll) > 14400:   # 300ms
                        del pre_roll[: len(pre_roll) - 14400]
            else:
                utter.extend(block)
                speech_ms += 100
                if level < max(start_thresh * 0.6, noise * 1.8):
                    silence += 100
                else:
                    silence = 0
                if silence >= silence_ms:
                    break
                if speech_ms >= max_utter * 1000:
                    break
        if not in_speech or speech_ms < min_speech_ms:
            if verbose:
                print("[vad] 未检测到有效语音 (noise=%.4f)" % noise)
            return None, 0.0
        pcm = bytes(utter)
        return pcm, len(pcm) / 2 / SRC_RATE


# ---------------- ASR ----------------

_rec = None


def get_recognizer(threads=4):
    global _rec
    if _rec is None:
        import sherpa_onnx
        _rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=os.path.join(ASR_DIR, "model.int8.onnx"),
            tokens=os.path.join(ASR_DIR, "tokens.txt"),
            num_threads=threads, use_itn=True)
    return _rec


def asr(pcm24k, threads=4):
    x = np.frombuffer(pcm24k[: len(pcm24k) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
    if x.size < SRC_RATE * 0.2:
        return ""
    y = resample_poly(x, 2, 3)      # 24k -> 16k
    rec = get_recognizer(threads)
    s = rec.create_stream()
    s.accept_waveform(ASR_RATE, y.astype(np.float32))
    rec.decode_stream(s)
    return s.result.text.strip()


# ---------------- 喇叭：上传 + 播放 ----------------

def pcm_to_wav(pcm, rate=16000, channels=1):
    """标准 44 字节头 WAV（设备只认这个）"""
    sw = 2
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" +
            b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * channels * sw, channels * sw, 16) +
            b"data" + struct.pack("<I", len(pcm)) + pcm)


def wav_to_48k(src_path):
    """任意音频 -> 16k mono s16 的标准 WAV bytes（鸭子上传接口实测只稳定接受16k，体积是48k的1/3）"""
    raw = tempfile.mktemp(suffix=".raw")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src_path,
                    "-f", "s16le", "-ac", "1", "-ar", "16000", raw], check=True)
    pcm = open(raw, "rb").read()
    os.unlink(raw)
    return pcm_to_wav(pcm, rate=16000), len(pcm) / 2 / 16000


def _duck_audio_state(host=DUCK):
    """鸭子音频状态：idle / listening / playing / recording，取不到返回 None"""
    try:
        d = json.loads(urllib.request.urlopen("http://%s:9528/api/status" % host, timeout=5).read())
        return (d.get("audio") or {}).get("state")
    except Exception:  # noqa: BLE001
        return None


def _duck_audio_stop(host=DUCK):
    """鸭子在播放/录音时上传会被拒(400)，先停掉。"""
    try:
        req = urllib.request.Request("http://%s:9528/api/audio/stop" % host, data=b"{}",
                                     headers={"Content-Type": "application/json", "X-Device-Test": "1"},
                                     method="POST")
        urllib.request.urlopen(req, timeout=6).read()
        return True
    except Exception:  # noqa: BLE001
        return False


def _duck_wait_idle(host=DUCK, tries=12, delay=0.2):
    """等到 idle；一直在播就主动 stop 再等。返回是否 idle。"""
    for i in range(tries):
        st = _duck_audio_state(host)
        if st == "idle" or st is None:
            return st == "idle"
        if i == 0 or i == 4:
            _duck_audio_stop(host)
        time.sleep(delay)
    return _duck_audio_state(host) == "idle"


def play_wav(wav_bytes, duration, volume=80, host=DUCK, settle=True):
    """上传 WAV 并触发播放。鸭子上一段还在播时会回 400/409，这里重试几次再放弃。"""
    last = None
    for attempt in range(1, 5):
        try:
            # 鸭子还在播放/录音时上传会被拒，先确保 idle
            _duck_wait_idle(host)
            req = urllib.request.Request("http://%s:9528/api/upload" % host, data=wav_bytes,
                                         headers={"Content-Type": "audio/wav", "X-Device-Test": "1"},
                                         method="POST")
            urllib.request.urlopen(req, timeout=30).read()
            body = json.dumps({"source": "upload", "volume": int(volume)}).encode()
            req = urllib.request.Request("http://%s:9528/api/audio/play" % host, data=body,
                                         headers={"Content-Type": "application/json", "X-Device-Test": "1"},
                                         method="POST")
            d = json.loads(urllib.request.urlopen(req, timeout=10).read())
            state = d.get("audio", {}).get("state")
            if settle:
                # 轮询播放状态，播完立即返回，尽快重开麦克风
                deadline = time.time() + min(duration + 2.0, 65)
                time.sleep(min(0.3, duration))
                while time.time() < deadline:
                    if _duck_audio_state(host) in ("idle", "listening", None):
                        break
                    time.sleep(0.2)
            return state
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 409, 503) and attempt < 4:
                time.sleep(0.6 * attempt)
                continue
            raise
    raise last


# ---------------- TTS ----------------

def tts_edge(text, voice="zh-CN-XiaoxiaoNeural", out=None):
    import edge_tts
    out = out or tempfile.mktemp(suffix=".mp3")

    async def _run():
        await edge_tts.Communicate(text, voice).save(out)

    asyncio.run(_run())
    return out


def tts_doubao(text, appid=None, token=None, voice=None, cluster=None):
    """火山引擎豆包语音合成 v1 HTTP（返回 mp3 路径）"""
    appid = appid or os.environ.get("DOUBAO_TTS_APPID", "")
    token = token or os.environ.get("DOUBAO_TTS_TOKEN", "")
    voice = voice or os.environ.get("DOUBAO_TTS_VOICE", "zh_female_shuangkuaisisi_moon_bigtts")
    cluster = cluster or os.environ.get("DOUBAO_TTS_CLUSTER", "volcano_tts")
    if not appid or not token:
        raise RuntimeError("缺少 DOUBAO_TTS_APPID / DOUBAO_TTS_TOKEN")
    payload = {
        "app": {"appid": appid, "token": token, "cluster": cluster},
        "user": {"uid": "s100-duck"},
        "audio": {"voice_type": voice, "encoding": "mp3", "speed_ratio": 1.0, "volume_ratio": 1.0},
        "request": {"reqid": str(uuid.uuid4()), "text": text, "text_type": "plain",
                    "operation": "query", "with_frontend": 1},
    }
    req = urllib.request.Request(
        "https://openspeech.bytedance.com/api/v1/tts",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer;%s" % token},
        method="POST")
    r = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if r.get("code") != 3000:
        raise RuntimeError("豆包TTS失败 code=%s msg=%s" % (r.get("code"), r.get("message")))
    out = tempfile.mktemp(suffix=".mp3")
    open(out, "wb").write(base64.b64decode(r["data"]))
    return out


# ---- BreezeBlue 云端 TTS（国内节点：列表 495ms / 首字节 ~1.5s）----
BREEZE_BASE = os.environ.get("BREEZE_BASE", "https://api.breezeblue.cn")
BREEZE_VOICE = os.environ.get("BREEZE_VOICE_ID", "voc_u0aV9w_YkFnTCMcG23v0I_xy")


def tts_breeze(text, voice=None, out=None, fmt=None, timeout=40):
    """Breeze TTS -> 本地音频路径（默认 mp3 24k/128k）。voice 可传 voice_id。"""
    key = os.environ.get("BREEZE_API_KEY", "")
    if not key:
        raise RuntimeError("缺少 BREEZE_API_KEY")
    vid = voice or BREEZE_VOICE
    fmt = fmt or os.environ.get("BREEZE_FORMAT", "mp3_24000_128")
    url = "%s/v1/text-to-speech/%s?output_format=%s" % (BREEZE_BASE.rstrip("/"), vid, fmt)
    req = urllib.request.Request(
        url, data=json.dumps({"text": text}, ensure_ascii=False).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"}, method="POST")
    audio = urllib.request.urlopen(req, timeout=timeout).read()
    if not audio:
        raise RuntimeError("Breeze 返回空音频")
    out = out or tempfile.mktemp(suffix="." + ("wav" if fmt.startswith("wav") else "mp3"))
    open(out, "wb").write(audio)
    return out


# ---- Piper 本地 TTS（ARM CPU 实测 RTF 0.08，最快）----
PIPER_MODEL = os.environ.get("PIPER_MODEL", os.path.join(os.environ.get("XGDUCK_ROOT", "/home/sunrise/duck_s100"), "models", "piper-zh", "zh_CN-huayan-medium.onnx"))
_piper_voice = None
_piper_path = None


def tts_piper(text, model=None, out=None):
    """Piper 合成，返回 wav 路径。22.05k mono。"""
    global _piper_voice, _piper_path
    import wave as _wave
    from piper import PiperVoice
    path = model or PIPER_MODEL
    if _piper_voice is None or _piper_path != path:
        _piper_voice = PiperVoice.load(path)
        _piper_path = path
    chunks = list(_piper_voice.synthesize(text))
    if not chunks:
        raise RuntimeError("piper 无输出")
    sr = getattr(chunks[0], "sample_rate", 22050)
    data = b"".join(c.audio_int16_bytes for c in chunks)
    out = out or tempfile.mktemp(suffix=".wav")
    w = _wave.open(out, "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes(data); w.close()
    return out


def synthesize(text, provider=None, voice=None):
    """返回 mp3 路径。provider: doubao | edge（默认按 .env 有无豆包凭据自动选）"""
    provider = provider or os.environ.get("TTS_PROVIDER", "")
    if not provider:
        if os.environ.get("BREEZE_API_KEY"):
            provider = "breeze"
        elif os.environ.get("DOUBAO_TTS_APPID") and os.environ.get("DOUBAO_TTS_TOKEN"):
            provider = "doubao"
        elif os.path.exists(PIPER_MODEL):
            provider = "piper"
        else:
            provider = "edge"
    if provider == "breeze":
        return tts_breeze(text, voice=voice)
    if provider == "doubao":
        return tts_doubao(text, voice=voice)
    if provider == "piper":
        return tts_piper(text, model=voice)
    return tts_edge(text, voice=voice or os.environ.get("EDGE_VOICE", "zh-CN-XiaoxiaoNeural"))


_TTS_CACHE = "/tmp/tts_cache"


def _cache_path(text, provider, voice):
    import hashlib
    h = hashlib.md5(("%s|%s|%s" % (provider, voice, text)).encode("utf-8")).hexdigest()[:20]
    return os.path.join(_TTS_CACHE, h + ".wav")


def say(text, provider=None, voice=None, volume=80, host=DUCK):
    """文本 -> 鸭子扬声器。返回 (provider, duration)。相同话术命中缓存，跳过合成。"""
    used = provider or os.environ.get("TTS_PROVIDER", "auto")
    path = _cache_path(text, used, voice)
    wav = None
    dur = None
    try:
        if os.path.exists(path) and os.path.getsize(path) > 1000:
            wav = open(path, "rb").read()
            dur = (len(wav) - 44) / 2.0 / 16000.0
    except Exception:
        wav = None
    if wav is None:
        # 通道兜底：首选 -> edge -> 本地 piper（断网也能出声）
        mp3 = None
        err = None
        tried = []
        for prov_try in [provider or used, "edge", "piper"]:
            if prov_try in tried:
                continue
            tried.append(prov_try)
            try:
                mp3 = synthesize(text, provider=prov_try,
                                 voice=None if prov_try == "piper" else voice)
                if prov_try != (provider or used):
                    print("[TTS 兜底] 已切 %s" % prov_try, flush=True)
                used = prov_try
                break
            except Exception as e:
                err = e
        if mp3 is None:
            raise err or RuntimeError("TTS 全部通道失败")
        wav, dur = wav_to_48k(mp3)
        os.unlink(mp3)
        try:
            os.makedirs(_TTS_CACHE, exist_ok=True)
            tmp = path + ".tmp"
            open(tmp, "wb").write(wav)
            os.replace(tmp, path)
        except Exception:
            pass
    play_wav(wav, dur, volume=volume, host=host)
    return used, dur


# ---------------- LLM ----------------

def llm_reply(messages, model=None, temperature=0.8, max_tokens=200):
    """豆包方舟 Chat Completions（OpenAI 兼容）。messages=[{"role","content"}]"""
    key = os.environ.get("ARK_API_KEY") or os.environ.get("LLM_API_KEY", "")
    if not key:
        raise RuntimeError("缺少 ARK_API_KEY（火山方舟）")
    base = os.environ.get("ARK_BASE") or os.environ.get("LLM_BASE", "https://ark.cn-beijing.volces.com/api/v3")
    model = model or os.environ.get("ARK_MODEL") or os.environ.get("LLM_MODEL", "doubao-seed-1-6-flash-250715")
    payload = {"model": model, "messages": messages,
               "temperature": temperature, "max_tokens": max_tokens}
    req = urllib.request.Request(base + "/chat/completions",
                                 data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + key},
                                 method="POST")
    r = json.loads(urllib.request.urlopen(req, timeout=60).read())
    return r["choices"][0]["message"]["content"].strip()