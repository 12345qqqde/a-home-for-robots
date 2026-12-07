#!/usr/bin/env python3
"""语音合成中转 (跑在有外网的电脑上): X5 没有外网时, 替它把文字合成为语音.

用法:
  py -3.10 tts_relay.py                 # 监听 0.0.0.0:9200
  py -3.10 tts_relay.py --port 9200 --bind 0.0.0.0

协议: X5 发来一段 UTF-8 文字后关闭写端; 本机回一段 mp3 然后断开.
只依赖 Python 标准库. 语音来自百度翻译的在线发音接口, 不需要密钥.
"""
import argparse
import hashlib
import socket
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

TTS_URL = 'https://fanyi.baidu.com/gettts?lan=zh&text=%s&spd=4&source=web'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')
CACHE = Path(__file__).resolve().parent / 'tts_cache'
MIN_GAP = 1.5                  # 发音接口对连续请求会回 503, 两次请求之间至少隔这么久
gaps = threading.Lock()
last = [0.0]
VOICE = ['zh-CN-XiaoyiNeural']    # 命令行的 --voice 会改它; 用列表方便函数里读到
EDGE_DOWN = [0.0]               # edge 连不上时, 到这个时间点之前不再试它 (省得每次都等)
ENGINE = ['edge']                   # edge: 微软晓伊 (最自然, 要联网) -> 失败自动用本机离线模型 -> 再退百度
_HERE = Path(__file__).resolve().parent
LOCAL_DIR = _HERE / 'tts_local' if (_HERE / 'tts_local').exists() else _HERE.parent / 'tts_local'
LOCAL = {'tts': None}
LOCAL_SID = [0]                  # 本机模型的音色编号: 0=年轻女声(267Hz) 2=女声 3=中性 1/4=男声


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def synth_local(text):
    """本机离线合成 (sherpa-onnx VITS 中文), 返回 wav 字节."""
    import io
    import wave

    import numpy as np
    import sherpa_onnx

    if LOCAL['tts'] is None:
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                    model=str(LOCAL_DIR / 'model.onnx'), lexicon=str(LOCAL_DIR / 'lexicon.txt'),
                    tokens=str(LOCAL_DIR / 'tokens.txt')),
                num_threads=2, debug=False, provider='cpu'),
            rule_fsts=','.join(str(LOCAL_DIR / f) for f in
                               ('date.fst', 'number.fst', 'phone.fst', 'new_heteronym.fst')),
            max_num_sentences=1)
        LOCAL['tts'] = sherpa_onnx.OfflineTts(cfg)
        log('local tts ready (%d Hz)' % LOCAL['tts'].sample_rate)
    a = LOCAL['tts'].generate(text, sid=int(LOCAL_SID[0]), speed=1.0)
    x = np.asarray(a.samples, np.float32)
    x = x / (np.abs(x).max() + 1e-9) * 0.70      # 留点余量, 太满会显得吵          # 拉到接近满幅, 模块功放没有音量控制
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(a.sample_rate)
        w.writeframes((x * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def synth_edge(text, voice):
    """微软 Edge 的神经网络语音, 最像真人. 返回 mp3 字节."""
    import asyncio

    import edge_tts

    async def run():
        parts = []
        async for ch in edge_tts.Communicate(text, voice).stream():
            if ch.get('type') == 'audio' and ch.get('data'):
                parts.append(ch['data'])
        return b''.join(parts)

    data = asyncio.run(asyncio.wait_for(run(), timeout=4))    # 微软那边常连不上, 只等 4 秒就换百度
    if len(data) < 1000 or not data.startswith(b'\xff'):
        raise RuntimeError('edge returned no audio (%d bytes)' % len(data))
    return data


def synth_baidu(text):
    url = TTS_URL % urllib.parse.quote(text)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://fanyi.baidu.com/'})
    data = urllib.request.urlopen(req, timeout=12).read()
    if len(data) < 1000 or not data.startswith(b'\xff'):
        raise RuntimeError('baidu response is not audio (%d bytes)' % len(data))
    return data


def synthesize(text):
    """返回音频字节. 优先用微软的晓伊 (最自然), 连不上就用本机离线模型, 最后才退百度."""
    CACHE.mkdir(exist_ok=True)
    key = (VOICE[0] + '|' + text) if ENGINE[0] == 'edge' else text
    f = CACHE / (hashlib.md5(key.encode('utf-8')).hexdigest() + '.mp3')
    if f.exists() and f.stat().st_size > 1000:
        return f.read_bytes()

    errors = []
    order = ['edge', 'local', 'baidu'] if ENGINE[0] == 'edge' else (
        ['local', 'baidu'] if ENGINE[0] == 'local' else ['baidu'])

    for eng in order:
        if eng == 'edge':
            if time.time() < EDGE_DOWN[0]:       # 刚失败过, 这 5 分钟跳过
                continue
            try:
                data = synth_edge(text, VOICE[0])
                f.write_bytes(data)
                return data
            except Exception as err:
                errors.append('edge: %s' % str(err)[:60])
                EDGE_DOWN[0] = time.time() + 300
                log('edge 连不上, 5 分钟内改用本机声音')
        elif eng == 'local':
            try:
                data = synth_local(text)
                f.write_bytes(data)
                return data
            except Exception as err:
                errors.append('local: %s' % str(err)[:60])
        else:
            for i in range(4):                   # 百度对连续请求会 503, 限速 + 退避
                with gaps:
                    wait = MIN_GAP - (time.monotonic() - last[0])
                    if wait > 0:
                        time.sleep(wait)
                    last[0] = time.monotonic()
                try:
                    data = synth_baidu(text)
                    f.write_bytes(data)
                    return data
                except Exception as err:
                    errors.append('baidu: %s' % str(err)[:40])
                    if i < 3:
                        time.sleep(0.8 * 2 ** i)
    raise RuntimeError('tts failed: ' + '; '.join(errors[-3:]))


def handle(conn, addr):
    conn.settimeout(20)
    try:
        buf = b''
        while b'\n' not in buf:
            b = conn.recv(65536)
            if not b:
                break
            buf += b
        text = buf.decode('utf-8', 'replace').strip()
        data = synthesize(text)
        conn.sendall(data)
        log('%s "%s" -> %d bytes' % (addr[0], text, len(data)))
    except Exception as err:
        log('%s ERROR %s' % (addr[0], err))
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser(description='替没有外网的 X5 合成语音')
    ap.add_argument('--bind', default='0.0.0.0')
    ap.add_argument('--port', type=int, default=9200)
    ap.add_argument('--voice', default='zh-CN-XiaoyiNeural',
                    help='edge 音色: zh-CN-XiaoxiaoNeural(温柔女) / zh-CN-XiaoyiNeural(活泼少女) / '
                         'zh-CN-YunxiNeural(年轻男) / zh-CN-YunxiaNeural(小男孩) / zh-CN-liaoning-XiaobeiNeural(东北话)')
    ap.add_argument('--engine', default='edge', choices=['edge', 'local', 'baidu'])
    ap.add_argument('--sid', type=int, default=0, help='本机音色: 0 年轻女声 / 2 女声 / 3 中性 / 1,4 男声')
    args = ap.parse_args()
    VOICE[0] = args.voice
    ENGINE[0] = args.engine
    LOCAL_SID[0] = args.sid
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((args.bind, args.port))
    s.listen(16)
    log('tts relay listening on %s:%d  engine=%s voice=%s' % (args.bind, args.port, args.engine, args.voice))
    while True:
        conn, addr = s.accept()
        threading.Thread(target=handle, args=(conn, addr), daemon=True).start()


if __name__ == '__main__':
    main()
