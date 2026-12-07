#!/usr/bin/env python3
"""离线唤醒 + 录音回传 (跑在 RDK X5 上, 不依赖外网).

持续监听麦克风 -> 听到 "小蝎小蝎" -> 录下后面说的话 -> 静音超过 silence 秒判定说完
-> 把这段录音 (16 kHz 单声道 wav) 发给指定地址.

唤醒词由 sherpa-onnx 的关键词检测模型完成 (kws_model/ 目录, 5 MB).
依赖: numpy, sherpa-onnx, arecord. 只用标准库之外这两样.

回传协议 (TCP):  8 字节 JSON 头长度 + JSON 头 + 8 字节 wav 长度 + wav 内容
  JSON 头: {"event": "voice", "duration": 秒, "keyword": "...", "time": "..."}
"""
import io
import json
import socket
import struct
import subprocess
import threading
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np

SR = 16000                     # 识别用的采样率
FRAME = 512                    # 每帧 32 ms
DEFAULT_MODEL = Path(__file__).resolve().parent / 'kws_model'
MCLK_PATH = '/sys/kernel/debug/clk/dsp_i2s1_mclk/clk_rate'


def force_mclk(fs=48000, mult=64):
    """把 I2S1 的主时钟改成 64 倍采样率 (3.072 MHz).

    X5 默认给 MCLK 24.5 MHz, 是 INMP441 这类数字麦克风规格上限 (3.2 MHz) 的 8 倍,
    麦克风拿这个时钟只会吐出几个噪声位. 改成 64 倍后正好等于位时钟, 麦克风才正常工作.
    这个设置改了就跑, 不写进设备树, 所以每次启动/播放后都要重设一次.
    """
    try:
        want = int(fs * mult)
        cur = int(open(MCLK_PATH).read())
        if abs(cur - want) > want * 0.01:
            with open(MCLK_PATH, 'w') as f:
                f.write(str(want))
            return int(open(MCLK_PATH).read())
    except Exception:
        return None
    return cur


def to_16k_mono(raw, capture):
    """把 arecord 读到的一段原始字节转成 16 kHz 单声道 float32.

    32 位立体声时, 麦克风是 24 位数据左对齐放在 32 位里, 除以 2^31 就是正确的
    [-1, 1) 归一化幅度, 不要再乘任何系数. 48k -> 16k 用三点平均, 顺带做抗混叠.
    """
    if capture == 's16_16k':
        return np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    a = np.frombuffer(raw, np.int32).reshape(-1, 2).astype(np.float32) / 2 ** 31   # 32 位立体声
    if len(a) < 3:
        return np.zeros(0, np.float32)
    ch = int(np.argmax(np.sqrt((a ** 2).mean(0))))        # 取信号更强的那个声道
    x = a[:, ch]
    n = len(x) // 3 * 3
    x = x[:n].reshape(-1, 3).mean(1)                       # 48k -> 16k
    x = x - x.mean()                                       # 去掉直流偏置, 否则识别会被带偏
    return np.clip(x, -1, 1)


class Listener(threading.Thread):
    """后台线程. 收到一段话后调用 on_voice(wav_bytes, meta), 并把录音发到 target() 返回的 (host, port)."""

    def __init__(self, model_dir=DEFAULT_MODEL, device='plughw:CARD=duplexaudioi2s1,DEV=0', capture='s32_48k', audio_in=None,
                 threshold=0.25, silence=1.0, min_len=0.4, max_len=15.0, preroll=0.5, gain=16.0, wait=8.0,
                 target=None, on_voice=None, on_wake=None, log=print):
        super().__init__(daemon=True)
        self.model_dir, self.device, self.capture, self.audio_in = Path(model_dir), device, capture, audio_in
        self.threshold, self.silence, self.min_len, self.max_len, self.preroll = threshold, silence, min_len, max_len, preroll
        # 应答完后等对方开口的最长时间, 等不到就回待机
        self.wait = float(wait)
        # 这块麦克风输出电平很低 (正常说话只有 -42 dB 左右), 送识别和存档前统一放大
        self.gain = float(gain)
        self.target, self.on_voice, self.on_wake, self.log = target, on_voice, on_wake, log
        self.hold = False                 # 机器人自己说话时置 True: 不识别也不录音
        self._follow_until = 0.0          # 追问窗口: 这段时间内不用再喊唤醒词
        self.enabled = True               # 置 False 可整体关闭
        self.kws = None

    # ---- 音频来源: 一律产出 16 kHz 单声道 float32 的小块
    def _gain(self, f):
        """自适应增益: 说话小声就放大, 说大声就不放 (固定大增益会把波形削平, 字音毁了就认不出)."""
        rms = float(np.sqrt((f ** 2).mean())) + 1e-9
        peak = float(np.abs(f).max()) + 1e-9
        g = min(self.gain, 0.08 / rms, 0.99 / peak)
        return f * g if g > 1.0 else f

    def follow(self, seconds=8.0):
        """开一个追问窗口: 回答完的这么多秒内, 对方直接说话就能接上, 不用再喊唤醒词."""
        self._follow_until = time.monotonic() + max(0.0, float(seconds))

    def _check_capture(self):
        """启动前试开一次录音. 失败时重新加载声卡驱动再试 (驱动若在开机早期加载, 录音会报 Invalid argument)."""
        force_mclk()
        self.log('listener: i2s1 mclk = %s Hz' % (force_mclk() or 'unknown'))
        cmd = ['arecord', '-D', self.device, '-f', 'S16_LE', '-r', '16000', '-c', '1', '-d', '1', '-q', '/dev/null']
        for attempt in range(3):
            r = subprocess.run(cmd, capture_output=True)
            if r.returncode == 0:
                return True
            err = r.stderr.decode('utf-8', 'replace').strip().splitlines()[-1:] or ['?']
            self.log('listener: capture test failed (%s)' % err[0][:80])
            if attempt == 0:
                subprocess.run(['modprobe', '-r', 'snd_soc_simple_card'], capture_output=True)
                time.sleep(1)
                subprocess.run(['modprobe', 'snd-soc-simple-card'], capture_output=True)
                time.sleep(2)
            else:
                time.sleep(2)
        return False

    def _chunks(self):
        if self.audio_in:                 # 测试用: 从 wav 文件读, 按实时速度喂
            with wave.open(str(self.audio_in)) as w:
                raw = w.readframes(w.getnframes())
            x = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
            step = SR // 10
            for i in range(0, len(x), step):
                yield x[i:i + step]
                time.sleep(0.1)
            for _ in range(30):             # 文件播完后补 3 秒静音, 让"说完了"的判定能触发
                yield np.zeros(step, np.float32)
                time.sleep(0.05)
            return
        if self.capture == 's16_16k':
            cmd = ['arecord', '-D', self.device, '-f', 'S16_LE', '-r', '16000', '-c', '1', '-t', 'raw', '-q']
            nbytes = 16000 * 2 // 10
        else:
            cmd = ['arecord', '-D', self.device, '-f', 'S32_LE', '-r', '48000', '-c', '2', '-t', 'raw', '-q']
            nbytes = 48000 * 2 * 4 // 10
        self.log('listener: capturing from %s (%s)' % (self.device, self.capture))
        if not self._check_capture():
            self.log('listener: DISABLED, cannot open capture device %s' % self.device)
            return
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            while True:
                raw = proc.stdout.read(nbytes)
                if not raw:
                    break
                yield to_16k_mono(raw, self.capture)
        finally:
            proc.kill()
            time.sleep(0.2)

    def _frames(self):
        """把任意长度的音频块切成 FRAME 长的帧."""
        pend = np.zeros(0, np.float32)
        for chunk in self._chunks():
            if not self.enabled or self.hold:
                continue
            pend = np.concatenate([pend, chunk])
            while len(pend) >= FRAME:
                yield pend[:FRAME]
                pend = pend[FRAME:]

    # ---- 回传
    @staticmethod
    def send(host, port, wav_bytes, meta, timeout=10):
        head = json.dumps(meta, ensure_ascii=False).encode('utf-8')
        s = socket.create_connection((host, int(port)), timeout=timeout)
        try:
            s.sendall(struct.pack('<Q', len(head)) + head + struct.pack('<Q', len(wav_bytes)) + wav_bytes)
        finally:
            s.close()

    # ---- 主循环
    def run(self):
        try:
            import sherpa_onnx
        except Exception as err:
            self.log('listener: sherpa_onnx unavailable: %s' % err)
            return
        m = self.model_dir
        enc = next(m.glob('encoder*.int8.onnx'))
        dec = next(m.glob('decoder*.int8.onnx'))
        joi = next(m.glob('joiner*.int8.onnx'))
        self.kws = sherpa_onnx.KeywordSpotter(
            tokens=str(m / 'tokens.txt'), encoder=str(enc), decoder=str(dec), joiner=str(joi),
            keywords_file=str(m / 'keywords_xiaoxie.txt'), num_threads=1, keywords_threshold=self.threshold)
        stream = self.kws.create_stream()
        self.log('listener: ready, wake word "小蝎小蝎", threshold %.2f' % self.threshold)
        ring = deque(maxlen=max(1, int(self.preroll * SR / FRAME)))
        dbg = deque(maxlen=int(6.0 * SR / FRAME))   # 最近 6 秒, 用来在"说完却没唤醒"时留证据
        last_dump = [0.0]
        loud_t, quiet_t = 0.0, 0.0
        levels = deque(maxlen=150)      # 最近约 5 秒的环境噪声, 用来定静音门限
        rec, quiet, t0 = [], 0.0, 0.0
        state, t_wait, t_ready = 'idle', 0.0, 0.0   # idle: 听唤醒词; wait: 应答完等提问; rec: 正在录
        armed = False                    # wait 里要先用一个安静帧确认喇叭声过去了, 才开始听人说话
        dur = FRAME / SR
        n = 0
        peak = -120.0                 # 这 4 秒里最响的一帧, 用来判断麦克风到底有没有收到声音
        for f in self._frames():
            n += 1
            if n % 128 == 0:          # 每 4 秒报一次音量: 环境底噪和峰值
                amb = float(np.percentile(levels, 10)) if levels else -120.0
                self.log('listener: heard peak %.0f dB (ambient %.0f dB, %s)' % (
                    peak, amb, {'idle': 'idle', 'wait': 'waiting', 'rec': 'recording'}[state]))
                peak = -120.0
            if n % 64 == 0:           # 每两秒多校一次主时钟 (播放后驱动可能把它改回 24.5 MHz)
                force_mclk()
            level = 20 * np.log10(np.sqrt((f ** 2).mean()) + 1e-9)
            peak = max(peak, level)
            levels.append(level)
            # 门限跟着环境噪声走: 这里底噪很稳, 固定门限会随房间变化而不准
            floor = float(np.percentile(levels, 10)) if len(levels) >= 30 else -70.0
            voiced_th = max(floor + 10.0, -50.0)

            if state == 'rec':
                # 正在录: 有声就继续, 连续静音够了就结束
                # 静音线取 "环境噪声" 和 "刚才说话峰值 -20 dB" 里更高的那个,
                # 否则房间本来的杂音会一直被当成说话, 录到 15 秒上限
                recent = float(np.max(list(levels)[-30:])) if len(levels) >= 30 else level
                quiet_th = max(floor + 8.0, recent - 20.0, -55.0)
                if level > quiet_th:
                    quiet = 0.0
                else:
                    quiet += dur
                rec.append(f)
                done = quiet >= self.silence and len(rec) * dur >= self.min_len
                if done or len(rec) * dur >= self.max_len:
                    self._finish(rec, t0)
                    rec, state = [], 'idle'
                    stream = self.kws.create_stream()  # 录完换个全新的解码流, 重置旧流有时会卡住不再识别
                continue

            if state == 'wait':
                # 应答完 "在呢" 后等对方开口; 等不到就回到待机, 不送空录音
                if self.hold:                       # 自己正在说话, 这期间不计时也不收音
                    t_wait = time.monotonic()
                    t_ready = time.monotonic() + 0.5   # 喇叭尾音过去再开始判断
                    armed = False
                    continue
                if time.monotonic() < t_ready:      # 冷却: 别把 "在呢" 的尾音当成提问
                    continue
                if not armed:
                    # 先等一个安静帧, 确认喇叭的余音真的没了, 再接受人说话
                    if level < voiced_th:
                        armed = True
                        t_wait = time.monotonic()   # 从安静那一刻开始算等待时间
                    elif time.monotonic() - t_wait > self.wait + 3:
                        state, armed = 'idle', False
                    continue
                if level > voiced_th:
                    rec = list(ring)[-max(1, int(0.3 * SR / FRAME)):] + [f]
                    quiet, t0, state = 0.0, time.time(), 'rec'
                    self.log('listener: speech started, recording')
                elif time.monotonic() - t_wait > self.wait:
                    state = 'idle'
                    self.log('listener: nobody spoke in %.0f s, back to idle' % self.wait)
                continue

            if time.monotonic() < self._follow_until:
                # 刚回答完, 开一个追问窗口: 直接说话就继续聊
                state, t_wait = 'wait', time.monotonic()
                t_ready = time.monotonic() + 0.3
                armed = False
                self._follow_until = 0.0
                self.log('listener: follow-up window open, no wake word needed')
                continue

            ring.append(f)
            dbg.append(f)
            # 说话结束 (连续安静 0.8 秒) 就把刚才那几秒存下来: 唤醒词要说完整才能判断
            now_m = time.monotonic()
            if level > -32:
                loud_t, quiet_t = now_m, 0.0
            elif loud_t:
                if quiet_t == 0.0:
                    quiet_t = now_m
                elif now_m - quiet_t > 0.8 and now_m - last_dump[0] > 15:
                    last_dump[0] = now_m
                    self._dump_debug(dbg, level)
                    loud_t, quiet_t = 0.0, 0.0
            # 必须连续送: 跳过静音帧等于把音频剪断, 唤醒词模型匹配不上
            stream.accept_waveform(SR, self._gain(f))
            hit = ''
            while self.kws.is_ready(stream):
                self.kws.decode_stream(stream)
                k = self.kws.get_result(stream).strip()
                if k:
                    hit = k
                    stream = self.kws.create_stream()   # 命中后也换新流
            if hit:
                state, t_wait = 'wait', time.monotonic()
                t_ready = time.monotonic() + 0.5      # 等应答的尾音过去再开始判断
                armed = False
                t0 = time.time()
                self.log('listener: wake word "%s" detected (level %.0f dB)' % (hit, level))
                if self.on_wake:
                    threading.Thread(target=self._safe, args=(self.on_wake,), daemon=True).start()

    def _dump_debug(self, frames, level):
        try:
            x = np.concatenate(list(frames))
            rms = float(np.sqrt((x ** 2).mean())) + 1e-9
            peak = float(np.abs(x).max()) + 1e-9
            x = x * min(self.gain, 0.08 / rms, 0.99 / peak)
            path = '/tmp/near_miss_%s.wav' % time.strftime('%H%M%S')
            with wave.open(path, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
            self.log('listener: 存了一段没唤醒的音频 %s (峰值 %.0f dB)' % (path, level))
        except Exception as err:
            self.log('listener: dump failed %s' % err)

    def _safe(self, fn, *a):
        try:
            fn(*a)
        except Exception as err:
            self.log('listener: callback error: %s' % err)

    def _finish(self, rec, t0):
        x = np.concatenate(rec)
        rms = float(np.sqrt((x ** 2).mean())) + 1e-9        # 整段算一个增益, 不像逐帧那样忽大忽小
        peak = float(np.abs(x).max()) + 1e-9
        x = x * min(self.gain, 0.08 / rms, 0.99 / peak)
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
        wav = buf.getvalue()
        meta = dict(event='voice', duration=round(len(x) / SR, 2), keyword='小蝎小蝎',
                    time=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t0)))
        self.log('listener: captured %.2f s of speech' % meta['duration'])
        if self.on_voice:
            self._safe(self.on_voice, wav, meta)
        if self.target:
            host, port = self.target()
            for i in range(3):                 # 电脑那边偶尔在重启服务, 重试几次别把这段丢了
                try:
                    self.send(host, port, wav, meta)
                    self.log('listener: sent to %s:%s' % (host, port))
                    break
                except Exception as err:
                    if i == 2:
                        self.log('listener: send failed after 3 tries: %s' % err)
                    else:
                        time.sleep(0.6 * 2 ** i)


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='唤醒词 "小蝎小蝎" 录音回传, 单独测试用')
    ap.add_argument('--audio-in', help='测试: 从 wav 文件 (16 kHz 单声道) 读音频, 不用麦克风')
    ap.add_argument('--device', default='plughw:CARD=duplexaudioi2s1,DEV=0')
    ap.add_argument('--capture', default='s32_48k', choices=['s32_48k', 's16_16k'])
    ap.add_argument('--return-to', default='127.0.0.1:9300', help='录音发往 host:port')
    ap.add_argument('--gain', type=float, default=16.0, help='输入放大倍数')
    ap.add_argument('--threshold', type=float, default=0.25, help='唤醒词门限, 越小越灵敏')
    a = ap.parse_args()
    host, port = a.return_to.rsplit(':', 1)
    ls = Listener(audio_in=a.audio_in, device=a.device, capture=a.capture, gain=a.gain,
                  threshold=a.threshold, target=lambda: (host, int(port)),
                  on_wake=lambda: print('** wake feedback here **'))
    ls.start()
    ls.join()
