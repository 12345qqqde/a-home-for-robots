"""RDK X5, frozen p3 SVM with the team's SPI display.

识别层由 skin_source 提供 (厂家协议不在本仓库), 本文件只负责把结果显示到
SPI 小屏 (DDC 橙球脸 + 好感度) 和 HDMI 面板."""
import argparse
import os
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
from skin_source import FastDecoder, LiveEngine, open_skin
from p3_board_numpy import predict

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
sys.path.insert(0, str(HERE))
from roboeyes_x5 import ILI9341, GPIO, DC_PIN, W, H          # noqa: E402
from x5_face import Affinity, FaceAnimator, GESTURES, LEVELS, start_feeder  # noqa: E402

changes = queue.SimpleQueue()
history = deque(maxlen=60)      # 识别记录, HDMI 面板读取
latest = {}                     # 最新一帧原始压力, HDMI 面板读取

from touch_lines import LINES   # 触摸时说的话, 语音服务会预缓存这些句子
_say_lock = threading.Lock()
_say_last = [0.0]


def voice_say(text, gap=1.2):
    """让语音服务说一句. 有间隔保护, 免得连续触发时叠成一片."""
    if not text:
        return
    now = time.monotonic()
    if now - _say_last[0] < gap or not _say_lock.acquire(blocking=False):
        return
    try:
        import socket as _s
        c = _s.create_connection(('127.0.0.1', 9100), timeout=3)
        c.sendall(text.encode('utf-8') + b'\n')
        c.shutdown(_s.SHUT_WR)
        try:
            c.recv(64)
        except Exception:
            pass
        c.close()
        _say_last[0] = now
    except Exception as err:
        print('say failed:', repr(err)[:80], flush=True)
    finally:
        _say_lock.release()


def control_server(port=9102):
    """收语音服务的"正在说话"信号, 让嘴巴跟着动."""
    import json as _j
    import socket as _s
    srv = _s.socket(_s.AF_INET, _s.SOCK_STREAM)
    srv.setsockopt(_s.SOL_SOCKET, _s.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', port))
    srv.listen(4)
    print('control listening on %d' % port, flush=True)
    while True:
        conn, _ = srv.accept()
        try:
            buf = b''
            while b'\n' not in buf:
                b2 = conn.recv(4096)
                if not b2:
                    break
                buf += b2
            for line in buf.split(b'\n'):
                line = line.strip()
                if not line:
                    continue
                try:
                    cmd = _j.loads(line.decode('utf-8'))
                except ValueError:
                    continue
                if cmd.get('cmd') == 'speaking':
                    on = bool(cmd.get('on'))
                    print('speaking', on, flush=True)
                    changes.put(('speaking', on))
        except Exception as err:
            print('control error:', repr(err)[:80], flush=True)
        finally:
            conn.close()


class Model:
    def __init__(self):
        self.p = np.load(Path(__file__).with_name('p3_svm_params.npz'), allow_pickle=False)
        np.testing.assert_array_equal(self.predict(self.p['check_x']), self.p['check_y'])

    def predict(self, x):
        return predict(self.p, x)


class Screen(ILI9341):
    """只刷新与上一帧不同的区域: 整屏约 100 ms, 只刷球约 50 ms."""

    FULL = True          # True: 每帧整屏重刷 (稳, 约 10 帧/秒); False: 只刷变化区域 (快, 但实测会花屏)

    def show(self, img, prev):
        box = (0, 0, W, H)
        if not self.FULL and prev is not None:
            diff = np.any(np.asarray(img) != np.asarray(prev), axis=2)
            ys, xs = np.nonzero(diff)
            if not len(ys):
                return 0
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        x0, y0, x1, y1 = box
        buf = self._to565(img.crop(box))
        self._window(x0, y0, x1, y1)
        GPIO.output(DC_PIN, 1)
        for off in range(0, len(buf), 4096):
            self.spi.writebytes2(buf[off:off + 4096])
        return (x1 - x0) * (y1 - y0)


self_fps = [0.0]


def draw(aff):
    """小屏线程: 收识别结果 -> 更新好感度 -> 播表情. 屏幕出错不影响识别, 2 秒后重试."""
    anim = FaceAnimator(aff)
    lcd = None
    prev_img = prev_key = None
    n = 0
    mark = time.monotonic()
    while True:
        try:
            while True:
                item = changes.get_nowait()
                if item[0] == 'gesture':
                    _, label, dur, lat = item
                    delta, dlevel, level = aff.apply(label)
                    history.append(dict(t=time.time(), label=label, dur=dur, lat=lat,
                                        delta=delta, score=aff.score))
                    print('gesture %d %s affinity %d(%+d) %s' % (
                        label + 1, GESTURES[label], aff.score, delta, LEVELS[level]), flush=True)
                    if dlevel < 0:
                        anim.sad()
                    else:
                        anim.react(label, level)
                    threading.Thread(target=voice_say, args=(LINES.get(label, ('',) * 3)[level],),
                                     daemon=True).start()
                elif item[0] == 'touch':
                    anim.set_touch(item[1])
                elif item[0] == 'speaking':
                    anim.speaking = item[1]
                elif item[0] == 'reset':
                    aff.reset()
                    anim.reaction = None
                    anim.hearts = []
                    print('affinity reset to', aff.score, flush=True)
        except queue.Empty:
            pass
        img, key = anim.frame()
        latest['face'] = img
        if key != prev_key:
            try:
                if lcd is None:
                    lcd = Screen()
                    prev_key = None
                    print('screen ready', flush=True)
                lcd.show(img, prev_img)
                prev_img, prev_key = img, key
                n += 1
            except Exception as err:
                print('screen error, retry in 2 s:', repr(err)[:200], flush=True)
                lcd = None
                time.sleep(2)
        if time.monotonic() - mark >= 5:
            print('screen %.1f fps, skin %.0f fps' % (n / 5, self_fps[0]), flush=True)
            n = 0
            mark = time.monotonic()
        time.sleep(1 / 60)


def status_text(eng, dec, holder):
    def text():
        feed = holder['feed']
        return '压力帧 %.0f 帧/秒 · 收到 %d 帧 · 校验错误 %d · 基线%s · HDMI 面板%s' % (
            holder['fps'][0], eng.n_frame, dec.stats['bad_crc'], '已建立' if eng.ready else '建立中',
            '正常' if feed is not None and feed.ok else '未开启')
    return text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-panel', action='store_true', help='不在 HDMI 上开实时面板')
    ap.add_argument('--reset-affinity', action='store_true', help='把好感度恢复为 50')
    args = ap.parse_args()

    aff = Affinity(HERE / 'affinity.json')
    if args.reset_affinity:
        aff.reset()
    print('affinity loaded:', aff.score, LEVELS[aff.level()], flush=True)

    model = Model()
    dec = FastDecoder()
    eng = LiveEngine(model, False, port=3, quiet=True)

    # 先让屏幕和"说话嘴型"跑起来: 皮肤没插也照样有脸, 不会整个进程退出
    threading.Thread(target=draw, args=(aff,), daemon=True).start()
    threading.Thread(target=control_server, daemon=True).start()   # 收"正在说话"信号, 嘴巴跟着动

    holder = {'fps': [0.0], 'feed': None}
    if not args.no_panel:
        holder['feed'] = start_feeder(eng, latest, history, aff, status_text(eng, dec, holder))

    # 数据源由 skin_source 适配: 厂家协议不公开, 这里只调用接口
    src = None
    while src is None:                     # 等电子皮肤接上; 没有皮肤时表情照常显示
        try:
            src = open_skin()
        except Exception as err:
            print('skin open error:', repr(err)[:80], flush=True)
            src = None
        if src is None:
            print('skin not found, retry in 2 s', flush=True)
            time.sleep(2)
    print('skin ready', flush=True)

    touching = False
    count = 0
    mark = time.monotonic()
    while True:
        raw = src.read()
        if not raw:
            continue
        frames, _ = dec.feed(bytes(raw))
        now = time.monotonic()
        for frame in frames:
            result = eng.push_frame(frame, now)
            latest['raw'] = frame
            if result:
                changes.put(('gesture', result['label'], result['dur'], result['lat']))
        now_touch = eng.in_event
        if now_touch != touching:
            touching = now_touch
            changes.put(('touch', touching))
        count += len(frames)
        if now - mark >= 5:
            self_fps[0] = holder['fps'][0] = count / 5
            print('frames', count, 'cap', dec.stats['pkt_c'], 'bad_crc', dec.stats['bad_crc'],
                  'ready', eng.ready, flush=True)
            count = 0
            mark = now


if __name__ == '__main__':
    main()
