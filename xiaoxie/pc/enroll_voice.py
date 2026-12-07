#!/usr/bin/env python3
"""声纹登记: 用 X5 的麦克风录几段话, 存成这个人的声纹.

用法:
  py -3.10 enroll_voice.py --name 主人                 # 录 3 段, 每段 6 秒
  py -3.10 enroll_voice.py --name 小明 --count 4 --sec 8
  py -3.10 enroll_voice.py --name 主人 --from-wav a.wav b.wav   # 用现成的录音

做三件事:
  1. 暂时停掉 X5 的语音服务, 把麦克风让出来 (录完会自动拉起来)
  2. 逐段录音, 取回电脑, 统一成 16 kHz 单声道
  3. 算相邻几段之间的相似度, 再写进 speakers.json; 相似度太低会提醒你重录
"""
import argparse
import io
import sys
import time
import wave
from pathlib import Path

import numpy as np

import x5sh
from speaker import Speaker

HERE = Path(__file__).resolve().parent
OUT = HERE / 'voice_enroll'
DEV = 'plughw:CARD=duplexaudioi2s1,DEV=0'


def to_wav16(raw, sr=48000):
    """X5 录的是 32 位立体声, 麦克风在左声道: 取信号强的声道, 三点平均降到 16 kHz."""
    a = np.frombuffer(raw, np.int32).reshape(-1, 2).astype(np.float32) / 2 ** 31
    ch = int(np.argmax(np.sqrt((a ** 2).mean(0))))
    x = a[:, ch]
    n = len(x) // 3 * 3
    x = x[:n].reshape(-1, 3).mean(1)
    x = x - x.mean()
    peak = float(np.abs(x).max()) + 1e-9
    if peak > 0.99:
        x = x * (0.99 / peak)
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def record(c, seconds):
    """在 X5 上录一段, 返回 wav 字节 (16 kHz 单声道)."""
    cmd = ("arecord -D '%s' -f S32_LE -r 48000 -c 2 -d %d -q /tmp/_enroll.wav "
           "&& wc -c < /tmp/_enroll.wav" % (DEV, seconds))
    rc, out, err = x5sh.run(c, cmd, timeout=seconds + 25)
    if rc != 0:
        raise RuntimeError('录音失败: %s' % (err.strip()[:120] or out.strip()[:120]))
    s = c.open_sftp()
    tmp = OUT / '_raw.wav'
    s.get('/tmp/_enroll.wav', str(tmp))
    s.close()
    data = tmp.read_bytes()
    tmp.unlink(missing_ok=True)
    # 解析 wav 里的 data 块
    i = data.find(b'data')
    return to_wav16(data[i + 8:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True, help='这个人叫什么, 例如 主人')
    ap.add_argument('--count', type=int, default=3, help='录几段, 默认 3')
    ap.add_argument('--sec', type=int, default=6, help='每段几秒, 默认 6')
    ap.add_argument('--from-wav', nargs='*', help='不录音, 直接用这些 wav 登记')
    ap.add_argument('--keep-service', action='store_true', help='不停语音服务 (麦克风可能被占用)')
    a = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    spk = Speaker()
    wavs = []

    if a.from_wav:
        wavs = [Path(p).read_bytes() for p in a.from_wav]
    else:
        c = x5sh.connect()
        try:
            if not a.keep_service:
                print('先停掉 X5 的语音服务, 把麦克风让出来 ...', flush=True)
                x5sh.run(c, 'systemctl stop x5-tts 2>/dev/null; sleep 1')
            for i in range(1, a.count + 1):
                print('\n第 %d/%d 段开始 (播完提示音就说话)' % (i, a.count), flush=True)
                # 让机器人自己出声提示, 人看不到我的终端
                x5sh.run(c, "aplay -D hw:CARD=duplexaudioi2s1,DEV=0 -q /tmp/pseg.wav", timeout=20)
                time.sleep(0.4)
                print('  录音中 %d 秒 ...' % a.sec, flush=True)
                wav = record(c, a.sec)
                x5sh.run(c, "aplay -D hw:CARD=duplexaudioi2s1,DEV=0 -q /tmp/pdone.wav", timeout=20)
                time.sleep(0.8)
                p = OUT / ('%s_%d.wav' % (a.name, int(time.time())))
                p.write_bytes(wav)
                wavs.append(wav)
                print('  录好了 (%.1f 秒) -> %s' % (len(wav) / 32000, p.name), flush=True)
        finally:
            if not a.keep_service:
                print('\n把语音服务拉起来 ...', flush=True)
                x5sh.run(c, 'systemctl start x5-tts 2>/dev/null || true')
            c.close()

    # 先看几段之间像不像 (同一个人的不同段应该 0.5 以上)
    E = [spk.embed(w) for w in wavs]
    sims = [float(E[i] @ E[i + 1]) for i in range(len(E) - 1)]
    print('\n相邻几段的相似度: %s' % ' '.join('%.2f' % s for s in sims))
    if sims and min(sims) < 0.40:
        print('注意: 有几段差异偏大 (低于 0.40), 可能是环境噪声或换人了, 结果可能不准.')

    n = spk.enroll(a.name, wavs)
    print('已登记 "%s", 现在有 %d 段声纹. 门限 %.2f' % (a.name, n, spk.threshold))
    print('说话人库: %s' % {k: len(v) for k, v in spk.people.items()})


if __name__ == '__main__':
    sys.exit(main())
