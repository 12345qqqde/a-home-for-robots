#!/usr/bin/env python3
"""语音播报服务 (跑在 RDK X5 上): 在指定地址和端口接收文字, 收到什么就实时说出来.

用法:
  python3 tts_server.py                          # 监听 0.0.0.0:9100, 同时支持 TCP 和 UDP
  python3 tts_server.py --port 9000 --bind 0.0.0.0
  python3 tts_server.py --relay 127.0.0.1:9200   # X5 没有外网时, 让电脑代为合成 (配合 tts_relay.py)

协议: 一段 UTF-8 文字就是一句话.
  TCP: 连上来把文字发完, 关闭写端或以换行结束; 播完后回 "OK" 或 "ERR 原因".
  UDP: 一个数据包就是一句, 不回执.

唤醒词 (默认开启): 听到 "小蝎小蝎" 后, 机器人应答一句并录下接着说的话, 静音 1 秒判定说完,
把录音 (16 kHz 单声道 wav) 发回"最近一次给它发过文字的那个地址"的 9300 端口 (或 --return-to 指定的地址).
接收端用同目录的 voice_recv.py. 协议: 8 字节 JSON 头长度 + JSON 头 + 8 字节 wav 长度 + wav 内容.
X5 上的 voice/ 目录也会留一份录音.

声音从 40 针上的音频模块出 (声卡 duplexaudioi2s1). 合成的语音按文字缓存在 cache/ 下, 同一句话只合成一次.
只依赖 Python 标准库、ffmpeg、aplay.
"""
import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / 'cache'
TTS_URL = 'https://fanyi.baidu.com/gettts?lan=zh&text=%s&spd=4&source=web'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')
CARD_NAME = 'duplexaudioi2s1'
FOLLOW = [8.0]                   # 回答完之后继续等追问的秒数, main() 里按参数覆盖
lock = threading.Lock()          # 一次只说一句
card_index = None
listener = None                  # 唤醒词监听线程 (Listener), 未启用时为 None
last_client = [None]             # 最近一次发文字来的地址, 唤醒后的录音回传给它


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def find_card(name=CARD_NAME):
    """按声卡名找编号. 找不到就加载驱动再找一次."""
    for attempt in range(2):
        try:
            for line in open('/proc/asound/cards'):
                if name in line:
                    return int(line.split('[')[0].strip())
        except OSError:
            pass
        if attempt == 0:
            subprocess.run(['modprobe', 'snd-soc-simple-card'], capture_output=True)
            time.sleep(1.5)
    return None


def normalize(text):
    """去掉首尾空白; 四位的 19xx / 20xx 按年份逐位读 (2026 -> 二零二六)."""
    text = text.strip()
    def year(m):
        return ' '.join('零一二三四五六七八九'[int(c)] for c in m.group(0))
    return re.sub(r'\b(19|20)\d{2}\b', year, text).strip()


def fetch_direct(text, mp3):
    """X5 自己联网合成 (百度翻译的在线发音接口)."""
    url = TTS_URL % urllib.parse.quote(text)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Referer': 'https://fanyi.baidu.com/'})
    data = urllib.request.urlopen(req, timeout=10).read()
    if len(data) < 1000 or not data.startswith(b'\xff'):
        raise RuntimeError('tts response is not audio (%d bytes)' % len(data))
    mp3.write_bytes(data)


def fetch_relay(text, relay, mp3):
    """X5 没有外网时, 把文字发给电脑上的 tts_relay.py, 取回 mp3."""
    host, port = relay.rsplit(':', 1)
    s = socket.create_connection((host, int(port)), timeout=15)
    try:
        s.sendall(text.encode('utf-8'))
        s.shutdown(socket.SHUT_WR)
        chunks = []
        while True:
            b = s.recv(65536)
            if not b:
                break
            chunks.append(b)
    finally:
        s.close()
    data = b''.join(chunks)
    # 中转可能回 mp3 (0xFF 帧头), 也可能回 wav (RIFF): 两种都收
    if len(data) < 1000 or not (data.startswith(b'\xff') or data.startswith(b'RIFF')):
        raise RuntimeError('relay returned no audio (%d bytes)' % len(data))
    mp3.write_bytes(data)


def to_wav(mp3, wav):
    """转成 32 位立体声 48 kHz, 并推到接近满幅 (模块的功放没有音量控制, 只能靠数字电平).

    必须用 32 位: 这块 I2S 声卡只有一条数据通路, 用 16 位播放会把时隙改成 16 位,
    之后录音按 32 位去读就整段错位 (录到的是大直流偏置的乱码), 麦克风等于聋了.
    """
    # 掐掉开头和结尾的静音: 合成出来的音频头上有 0.1-0.3 s 空白, 回应会显得慢半拍
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', str(mp3),
                    '-af', 'silenceremove=start_periods=1:start_silence=0.02:start_threshold=-45dB,'
                           'areverse,silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB,areverse,'
                           'volume=4dB,alimiter=limit=0.97:level=false',
                    '-ar', '48000', '-ac', '2', '-acodec', 'pcm_s32le', str(wav)], check=True)


def notify_eyes(on):
    """告诉表情程序"现在在说话", 让嘴巴跟着动; 连不上就算了."""
    try:
        c = socket.create_connection(('127.0.0.1', 9102), timeout=1.0)
        try:
            c.sendall(json.dumps({'cmd': 'speaking', 'on': bool(on)}).encode() + b'\n')
        finally:
            c.close()
    except Exception as err:
        log('notify_eyes(%s) failed: %r' % (on, err))


def prepare(text, relay=None):
    """只合成并缓存, 不播放. 返回 wav 路径."""
    text = normalize(text)
    if not text:
        return None
    CACHE.mkdir(exist_ok=True)
    wav = CACHE / (hashlib.sha1(text.encode('utf-8')).hexdigest() + '.wav')
    if not wav.exists():
        mp3 = CACHE / (wav.stem + '.mp3')
        if relay:
            try:
                fetch_relay(text, relay, mp3)
            except Exception as err:
                log('relay: %s' % err)
        if not mp3.exists():
            fetch_direct(text, mp3)
        to_wav(mp3, wav)
        mp3.unlink(missing_ok=True)
    return wav


def speak(text, relay=None):
    """合成 (必要时) 并播放一句. 返回实际朗读的文字."""
    global card_index
    text = normalize(text)
    if not text:
        return ''
    if card_index is None:
        card_index = find_card()
    if card_index is None:
        raise RuntimeError('sound card %s not found' % CARD_NAME)
    CACHE.mkdir(exist_ok=True)
    wav = CACHE / (hashlib.sha1(text.encode('utf-8')).hexdigest() + '.wav')
    with lock:
        if not wav.exists():
            mp3 = CACHE / (wav.stem + '.mp3')
            errors = []
            done = False
            if relay:
                try:
                    fetch_relay(text, relay, mp3)
                    done = True
                except Exception as err:
                    errors.append('relay: %s' % err)
            if not done:
                try:
                    fetch_direct(text, mp3)
                    done = True
                except Exception as err:
                    errors.append('direct: %s' % err)
            if not done:
                raise RuntimeError('tts failed: ' + '; '.join(errors))
            to_wav(mp3, wav)
            mp3.unlink(missing_ok=True)
        t = time.monotonic()
        if listener:
            listener.hold = True            # 自己说话时不识别唤醒词, 也不录音
        log('speak "%s": 准备 %.0f ms' % (text[:14], (time.monotonic() - t) * 1000))
        notify_eyes(True)
        try:
            r = subprocess.run(['aplay', '-D', 'hw:%d,0' % card_index, '-q', str(wav)])
            if r.returncode != 0:       # 万一声卡不认这个格式, 退回插件的自动转换
                subprocess.run(['aplay', '-D', 'plughw:%d,0' % card_index, '-q', str(wav)], check=True)
        finally:
            notify_eyes(False)
            if listener:
                time.sleep(0.3)             # 等喇叭的尾音过去
                listener.hold = False
                if FOLLOW[0]:                      # 说完开追问窗口, 下一句不用再喊唤醒词
                    listener.follow(FOLLOW[0])
            try:                            # 播放后驱动会把主时钟改回 24.5 MHz, 立刻恢复成 3.072 MHz
                import listener as lm
                lm.force_mclk()
            except Exception:
                pass
    log('said "%s" (%.1f s)' % (text, time.monotonic() - t))
    return text


def tcp_client(conn, addr, relay):
    conn.settimeout(20)
    try:
        buf = b''
        while b'\n' not in buf:
            b = conn.recv(65536)
            if not b:
                break
            buf += b
        text = buf.decode('utf-8', 'replace')
        if text.strip():
            last_client[0] = addr[0]        # 记下是谁在发话, 唤醒后的录音回传给这个地址
        said = speak(text, relay)
        log('TCP %s -> "%s"' % (addr[0], said))
        try:
            conn.sendall(b'OK\n')
        except OSError:
            pass
    except Exception as err:
        log('TCP %s ERROR %s' % (addr[0], err))
        try:
            conn.sendall(('ERR %s\n' % err).encode('utf-8'))
        except OSError:
            pass
    finally:
        conn.close()


def serve_tcp(sock, relay):
    while True:
        conn, addr = sock.accept()
        threading.Thread(target=tcp_client, args=(conn, addr, relay), daemon=True).start()


def serve_udp(sock, relay):
    while True:
        data, addr = sock.recvfrom(65536)
        last_client[0] = addr[0]
        try:
            log('UDP %s -> "%s"' % (addr[0], speak(data.decode('utf-8', 'replace'), relay)))
        except Exception as err:
            log('UDP %s ERROR %s' % (addr[0], err))


def main():
    ap = argparse.ArgumentParser(description='收到什么文字就实时说出来')
    ap.add_argument('--bind', default='0.0.0.0', help='监听地址, 默认所有网卡')
    ap.add_argument('--port', type=int, default=9100, help='监听端口 (TCP 和 UDP 用同一个)')
    ap.add_argument('--relay', default=None, help='没有外网时代为合成的主机, 如 127.0.0.1:9200')
    ap.add_argument('--no-tcp', action='store_true')
    ap.add_argument('--no-udp', action='store_true')
    ap.add_argument('--startup-line', default='', help='启动时说的一句话, 默认不说')
    g = ap.add_argument_group('唤醒词 "小蝎小蝎" 录音回传')
    g.add_argument('--no-listen', action='store_true', help='关闭唤醒词监听')
    g.add_argument('--return-to', default=None, help='录音固定发往 host:port; 不填则发给最近一次发文字来的地址')
    g.add_argument('--return-port', type=int, default=9300, help='对方接收录音的端口, 默认 9300')
    g.add_argument('--return-fallback', default='127.0.0.1', help='还没有人发过文字时, 录音先发给这个地址')
    g.add_argument('--mic', default='plughw:CARD=duplexaudioi2s1,DEV=0', help='录音设备 (按声卡名, 不受卡号顺序影响)')
    g.add_argument('--capture', default='s32_48k', choices=['s32_48k', 's16_16k'], help='录音格式: s32_48k 兼容大多数 I2S 麦克风')
    g.add_argument('--wake-prompt', default='在呢', help='听到唤醒词后应答一句; 传空字符串则不出声')
    g.add_argument('--threshold', type=float, default=0.25, help='唤醒词判定门限, 越小越容易触发')
    g.add_argument('--gain', type=float, default=16.0, help='麦克风输入放大倍数 (这块麦克风电平很低)')
    g.add_argument('--follow', type=float, default=8.0, help='说完一句后继续等追问的秒数, 0 表示每次都要重新喊唤醒词')
    args = ap.parse_args()
    FOLLOW[0] = float(args.follow)

    global card_index, listener
    card_index = find_card()
    log('sound card %s -> %s' % (CARD_NAME, 'hw:%d,0' % card_index if card_index is not None else 'NOT FOUND'))
    try:   # 列出本机 IPv4 地址, 方便别人知道往哪儿发
        ips = re.findall(r'inet (\d+\.\d+\.\d+\.\d+)/', subprocess.run(
            ['ip', '-4', '-o', 'addr'], capture_output=True, text=True).stdout)
    except OSError:
        ips = []
    log('listening on %s:%d  (this board: %s)  relay=%s' % (args.bind, args.port, ips or '?', args.relay))

    if not args.no_udp:
        u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        u.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        u.bind((args.bind, args.port))
        threading.Thread(target=serve_udp, args=(u, args.relay), daemon=True).start()
    if not args.no_tcp:
        t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        t.bind((args.bind, args.port))
        t.listen(16)
        threading.Thread(target=serve_tcp, args=(t, args.relay), daemon=True).start()

    # 开机自检: 默认只写日志不出声; 用 --startup-line "要说的话" 可改成启动时说出来
    try:
        if args.startup_line:
            speak(args.startup_line, args.relay)
        else:
            log('self test skipped (no --startup line); tts relay=%s' % (args.relay or 'direct'))
    except Exception as err:
        log('self test failed: %s' % err)

    if not args.no_listen:
        import listener as listener_mod
        fixed = args.return_to.rsplit(':', 1) if args.return_to else None

        def target():
            if fixed:
                return fixed[0], int(fixed[1])
            return last_client[0] or args.return_fallback, args.return_port

        def on_wake():
            if args.wake_prompt:
                speak(args.wake_prompt, args.relay)

        try:                                  # 开机先把应答句合成好存进缓存, 唤醒后立刻能说
            if args.wake_prompt:
                prepare(args.wake_prompt, args.relay)
                log('wake prompt "%s" cached' % args.wake_prompt)
        except Exception as err:
            log('wake prompt cache failed (will synthesize on first wake): %s' % err)

        def precache_lines():
            """把触摸时说的话也先合成好, 现场说不用等网络."""
            from touch_lines import LINES
            for rows in LINES.values():
                for line in set(rows):
                    try:
                        prepare(line, args.relay)
                    except Exception as err:
                        log('precache %r failed: %s' % (line, err))
            log('touch lines cached')

        threading.Thread(target=precache_lines, daemon=True).start()

        voice_dir = HERE / 'voice'
        voice_dir.mkdir(exist_ok=True)

        def on_voice(wav, meta):
            name = voice_dir / ('%s.wav' % meta['time'].replace(' ', '_').replace(':', '-'))
            name.write_bytes(wav)                       # X5 上也留一份, 回传失败时不丢
            log('listener: saved %s' % name)

        listener = listener_mod.Listener(device=args.mic, capture=args.capture, target=target, gain=args.gain,
                                         on_voice=on_voice, on_wake=on_wake, threshold=args.threshold, log=log)
        listener.start()
        log('wake word listening on; recordings go to %s:%d' % (fixed or 'last sender / ' + args.return_fallback, int(fixed[1]) if fixed else args.return_port))
    while True:
        time.sleep(3600)


if __name__ == '__main__':
    main()
