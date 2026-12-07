"""小蝎表情与状态面板: DDC2026 橙球脸、好感度记忆、HDMI 实时面板.

只负责显示, 不含皮肤识别逻辑. 识别部分由 skin_source.LiveEngine 与
p3_board_numpy.predict 完成, 这里只读取它们的结果.
"""
import base64
import glob
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 320, 240
ORANGE = (255, 60, 0)           # DDC 2026 标志橙
WHITE = (255, 255, 255, 255)
D = 196                         # 球直径
CX, BOTTOM = 160, 222           # 球心 x, 球底 y
EYE_Y = BOTTOM - D // 2 - 10
EYE_DX = 30
MOUTH_Y = EYE_Y + 40

GESTURES = ('抚摸', '拍打', '按压')   # 标签 0/1/2
DELTA = (4, -8, 0)              # 每次动作的好感度变化
LOW_MAX, HIGH_MIN = 34, 70      # 好感度档位
LEVELS = ('陌生', '熟悉', '亲密')
COLORS = ((255, 105, 180), (232, 80, 16), (60, 150, 235))   # 面板上三种手势的颜色


# ---------------------------------------------------------------- 基础图形
def _stroke(d, pts, w, fill=WHITE):
    d.line(pts, fill=fill, width=int(w), joint='curve')
    r = w / 2
    for x, y in (pts[0], pts[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _heart_pts(cx, cy, s):
    out = []
    for i in range(28):
        t = 2 * math.pi * i / 28
        out.append((cx + s * 16 * math.sin(t) ** 3 / 16,
                    cy - s * (13 * math.cos(t) - 5 * math.cos(2 * t)
                              - 2 * math.cos(3 * t) - math.cos(4 * t)) / 16))
    return out


def _heart_image(size, fill):
    im = Image.new('RGBA', (size * 3, size * 3), (0, 0, 0, 0))
    ImageDraw.Draw(im).polygon(_heart_pts(size * 1.5, size * 1.5, size * 1.25), fill=fill)
    return im


def make_orb():
    """DDC 主形象: 饱和正红的亮面球. 颜色取自官网原图:
    暗部 (150,4,2), 本色 (250,8,0), 左上亮部 (254,167,98), 一小点白色反光."""
    ss = 4
    n = D * ss
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    c, r = (n - 1) / 2, n / 2
    nx, ny = (x - c) / r, (y - c) / r
    dist = np.hypot(nx, ny)
    shade = np.clip((np.hypot(nx + 0.38, ny + 0.42) / 1.6 - 0.35) / 0.65, 0, 1)[..., None] ** 1.3
    base = np.array([250, 10, 0], np.float32)
    dark = np.array([150, 4, 2], np.float32)
    col = base + (dark - base) * shade
    s1 = (np.clip(1 - np.hypot((nx + 0.42) / 0.50, (ny + 0.48) / 0.42), 0, 1) ** 2 * 0.75)[..., None]
    col = col + (np.array([255, 150, 80], np.float32) - col) * s1        # 左上的暖色亮部, 不发白
    s3 = (np.clip(1 - np.hypot((nx + 0.70) / 0.16, (ny - 0.30) / 0.26), 0, 1) ** 2 * 0.35)[..., None]
    col = col + (np.array([255, 120, 70], np.float32) - col) * s3        # 左下的边缘反光
    s2 = (np.clip(1 - np.hypot((nx + 0.50) / 0.15, (ny + 0.56) / 0.10), 0, 1) ** 0.7 * 0.92)[..., None]
    lit = col + (255 - col) * s2                                         # 一小点白色高光
    alpha = np.clip((1 - dist) * r, 0, 1)
    rgba = np.dstack([np.clip(lit, 0, 255), alpha[..., None] * 255]).astype(np.uint8)
    ball = Image.fromarray(rgba).resize((D, D), Image.LANCZOS)
    canvas = Image.new('RGBA', (W, H), ORANGE + (0,))
    canvas.paste(ball, (CX - D // 2, BOTTOM - D), ball)
    return canvas


def _eye(d, kind, x, y, q, h):
    """kind: bar 竖条 | lt < | gt > | al \\ | ar /.  q 是睁开程度 0..1.3."""
    w = 15
    if kind == 'bar':
        hh = max(3.0, h * q)
        if hh < w:                      # 闭眼: 一道短横
            hw = 11
            _stroke(d, [(x - hw + hh / 2, y), (x + hw - hh / 2, y)], hh)
        else:
            d.rounded_rectangle((x - w / 2, y - hh / 2, x + w / 2, y + hh / 2),
                                radius=w / 2, fill=WHITE)
        return
    s = max(float(q), 0.12)
    if kind in ('lt', 'gt'):
        g = 1 if kind == 'lt' else -1
        _stroke(d, [(x + 13 * g * s, y - 27 * s), (x - 12 * g * s, y),
                    (x + 13 * g * s, y + 27 * s)], max(3, round(w * s)))
    else:                               # 生气: 内低外高的斜条 \ /
        g = 1 if kind == 'al' else -1
        _stroke(d, [(x - 6 * g * s, y - 26 * s), (x + 7 * g * s, y + 24 * s)],
                max(3, round(w * s)))


TALK = {'on': False, 'phase': 0.0}


def _mouth(d, kind):
    y = MOUTH_Y
    if kind == 'line':
        _stroke(d, [(150, y + 2), (170, y + 2)], 6)
    elif kind == 'flat':                # 无语的长横
        _stroke(d, [(141, y + 2), (179, y + 2)], 6)
    elif kind == 'smile':
        d.arc((133, y - 13, 187, y + 31), 0, 180, fill=WHITE, width=7)
    elif kind == 'open':
        d.pieslice((134, y - 4, 186, y + 40), 0, 180, fill=WHITE)   # 张嘴笑, 不画舌头
    elif kind == 'frown':
        d.arc((136, y - 12, 184, y + 26), 180, 360, fill=WHITE, width=6)
    elif kind == 'pout':                # 撅嘴 ε
        _stroke(d, [(168, y + 3), (161, y + 1), (155, y + 2), (150, y + 5),
                    (148, y + 9), (150, y + 13), (154, y + 16), (160, y + 17),
                    (154, y + 19), (150, y + 22), (149, y + 26), (152, y + 30),
                    (158, y + 32), (164, y + 32), (170, y + 29)], 6)
    elif kind == 'wavy':
        _stroke(d, [(139 + 6 * i, y + 2 + 4 * math.sin(i * math.pi)) for i in range(8)], 6)
    elif kind == 'talk':                # 说话中: 随相位开合
        h = 5 + 13 * (0.5 + 0.5 * math.sin(TALK['phase']))
        d.ellipse((149, y + 3 - h, 171, y + 3 + h), fill=WHITE)
    elif kind == 'cat':                 # ω
        d.arc((139, y - 8, 161, y + 16), 180, 360, fill=WHITE, width=6)
        d.arc((159, y - 8, 181, y + 16), 180, 360, fill=WHITE, width=6)


def _drop(d, x, y, s, fill=(205, 236, 255, 255)):
    d.ellipse((x - 6 * s, y - 5 * s, x + 6 * s, y + 7 * s), fill=fill)
    d.polygon([(x - 4.5 * s, y), (x, y - 12 * s), (x + 4.5 * s, y)], fill=fill)


def _decor(d, kind, u=0.0):
    if kind == 'anger':
        x, y = CX + 64, EYE_Y - 52
        for a, b in (((-10, -10), (-4, -4)), ((4, 4), (10, 10)),
                     ((10, -10), (4, -4)), ((-4, 4), (-10, 10))):
            _stroke(d, [(x + a[0], y + a[1]), (x + b[0], y + b[1])], 4)
    elif kind == 'sweat':
        _drop(d, CX + 80, EYE_Y - 44 + 8 * u, 1.0)
    elif kind == 'tear':
        _drop(d, CX + 44, EYE_Y + 30 + 16 * u, 0.8)
    elif kind == 'zzz':
        for i in range(3):
            s = 7 - 2 * i
            x, y = CX + 66 + 11 * i, EYE_Y - 34 - 12 * i - 6 * u
            _stroke(d, [(x, y), (x + s, y), (x, y + s), (x + s, y + s)], 3)


# ---------------------------------------------------------------- 好感度
class Affinity:
    """好感度 0..100, 掉电保留. 抚摸 +4, 拍打 -8, 按压不变."""
    STEP = 20

    def __init__(self, path):
        self.path = Path(path)
        self.score, self.counts = 50, [0, 0, 0]
        self.load()

    def load(self):
        try:
            data = json.loads(self.path.read_text())
            self.score = int(max(0, min(100, data['score'])))
            self.counts = list(data.get('counts', [0, 0, 0]))
        except Exception:
            pass

    def save(self):
        try:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(score=self.score, counts=self.counts)))
            os.replace(tmp, self.path)
        except Exception as err:
            print('affinity save failed:', err, flush=True)

    def reset(self):
        self.score, self.counts = 50, [0, 0, 0]
        self.save()

    def level(self):
        return 0 if self.score <= LOW_MAX else (2 if self.score >= HIGH_MIN else 1)

    def apply(self, label):
        """返回 (变化量, 档位是否变化, 新档位)."""
        before = self.level()
        self.score = int(max(0, min(100, self.score + DELTA[label])))
        self.counts[label] += 1
        self.save()
        after = self.level()
        return DELTA[label], after - before, after


# ---------------------------------------------------------------- 表情动画
class FaceAnimator:
    """每帧给一张 320x240 图. 动作识别完成后调用 react(), 实时接触状态用 set_touch()."""
    DUR = {'pet': 1.8, 'hit': 1.6, 'press': 1.8, 'sad': 2.0}
    KIND = ('pet', 'hit', 'press')

    def __init__(self, affinity):
        self.aff = affinity
        self.orb = make_orb()
        self.bg = Image.new('RGB', (W, H), ORANGE)
        y, x = np.mgrid[-1:1:40j, -1:1:84j].astype(np.float32)
        a = np.clip(1 - np.hypot(x, y), 0, 1) ** 1.5 * 110
        self.shadow = Image.fromarray(np.dstack(
            [np.full(a.shape, 150, np.uint8), np.full(a.shape, 20, np.uint8),
             np.zeros_like(a, np.uint8), a.astype(np.uint8)]))
        blush = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(blush).ellipse((CX - 78, EYE_Y + 16, CX - 44, EYE_Y + 36), fill=(255, 150, 150, 150))
        ImageDraw.Draw(blush).ellipse((CX + 44, EYE_Y + 16, CX + 78, EYE_Y + 36), fill=(255, 150, 150, 150))
        self.blush = blush
        self.heart_on = _heart_image(6, WHITE)
        self.heart_off = _heart_image(6, (255, 255, 255, 70))
        self.reaction = None
        self.touch = False
        self.hearts = []
        self.t0 = time.monotonic()
        self.next_blink = self.t0 + random.uniform(1.5, 4)
        self.blink_t0 = None
        self.next_glance = self.t0 + random.uniform(2, 5)
        self.glance_until = 0
        self.glance = 0
        self.last_t = self.t0
        self.speaking = False             # 正在说话: 嘴巴跟着语音开合
        self._img = self._key = None

    # ---- 输入
    def react(self, label, level=None):
        kind = self.KIND[label]
        lv = self.aff.level() if level is None else level
        dur = self.DUR[kind]
        self.reaction = dict(kind=kind, lv=lv, t0=time.monotonic(), dur=dur)
        n = {'pet': (0, 2, 6), 'hit': (0, 0, 0), 'press': (0, 0, 0)}[kind][lv]
        for i in range(n):
            self.hearts.append(dict(x=CX + random.uniform(-34, 34), y=EYE_Y - 34,
                                    vx=random.uniform(-16, 16), vy=random.uniform(-46, -30),
                                    s=random.uniform(4.5, 7.5), life=random.uniform(1.0, 1.4), age=-i * 0.12))

    def sad(self):
        self.reaction = dict(kind='sad', lv=0, t0=time.monotonic(), dur=self.DUR['sad'])

    def set_touch(self, on):
        self.touch = bool(on)

    # ---- 姿态
    def _idle(self, lv, now):
        p = dict(le='bar', re='bar', q=1.0, eh=54, mo='line', dx=0, dy=0, sx=1.0, sy=1.0,
                 blush=0, decor=(), shift=0, eye_dy=0)
        if lv == 0:
            p.update(q=0.62, mo='frown')
        elif lv == 2:
            p.update(re='lt', mo='smile', dy=-round(1.5 + 1.5 * math.sin(2 * math.pi * (now - self.t0) / 2.4), 1))
        if now >= self.next_glance:
            self.glance = random.choice((-1, 0, 0, 1)) * (-8 if lv == 0 else 6)
            self.glance_until = now + random.uniform(0.8, 1.6)
            self.next_glance = now + random.uniform(2.5, 6)
        if now > self.glance_until:
            self.glance = 0
        if self.glance and p['re'] == 'lt':
            p['re'] = 'bar'
        p['shift'] = self.glance
        if now >= self.next_blink:
            self.blink_t0 = now
            self.next_blink = now + random.uniform(2.2, 5.5) + (1.5 if lv == 0 else 0)
        if self.blink_t0 is not None:
            u = (now - self.blink_t0) / 0.16
            if u >= 1:
                self.blink_t0 = None
            else:
                p['q'] = p['q'] * (1 - math.sin(math.pi * u))
        if self.touch:
            p['q'] *= 0.86
            p['dy'] += 1
        return p

    def _reaction(self, r, u):
        k, lv = r['kind'], r['lv']
        p = dict(le='bar', re='bar', q=1.0, eh=54, mo='line', dx=0, dy=0, sx=1.0, sy=1.0,
                 blush=0, decor=(), shift=0, eye_dy=0)
        if k == 'pet':
            hop = abs(math.sin(3 * math.pi * u)) * (1 - 0.35 * u)
            if lv == 0:
                p.update(q=0.6, mo='flat', dx=-round(4 * math.sin(math.pi * u)))
            elif lv == 1:
                p.update(re='lt', mo='smile', dy=-round(10 * hop))
            else:
                p.update(re='lt', mo='open', dy=-round(14 * hop), blush=1)
            if lv >= 1:
                p['sy'] = round(1 + 0.05 * math.sin(6 * math.pi * u), 2)
        elif k == 'hit':
            env = 1 - 0.55 * u
            if lv == 0:
                p.update(le='al', re='ar', mo='pout', decor=('anger',),
                         dx=round(8 * math.sin(2 * math.pi * 9 * u) * env))
            elif lv == 1:
                p.update(mo='pout', decor=('sweat',),
                         dx=round(5 * math.sin(2 * math.pi * 9 * u) * env))
            else:
                p.update(q=1.25, mo='wavy', decor=('tear',),
                         dx=round(3 * math.sin(2 * math.pi * 8 * u) * env))
        elif k == 'press':
            sq = 0.10 * (1 - max(0.0, (u - 0.55) / 0.45))
            p.update(le='gt', re='lt', mo='flat' if lv == 0 else 'cat',
                     sy=round(1 - sq, 2), sx=round(1 + sq * 0.6, 2))
            if lv == 2:
                p.update(decor=('zzz',), blush=1)
        else:                               # sad: 好感度掉到最低档
            p.update(q=0.6, mo='frown', decor=('tear',), dx=round(1.5 * math.sin(2 * math.pi * 0.8 * u)))
        if k != 'press':
            pop = 1 + 0.08 * math.sin(math.pi * min(u * 5, 1))
            p['sx'] = round(p['sx'] * pop, 2)
            p['sy'] = round(p['sy'] * pop, 2)
        return p

    # ---- 渲染
    def _render(self, p):
        img = self.bg.copy()
        lift = -p['dy']
        if lift > 0:
            sh = self.shadow.resize((max(8, int(168 * (1 - lift / 90))), 12))
            img.paste(sh, (CX - sh.width // 2 + p['dx'], BOTTOM - 6), sh)
        else:
            img.paste(self.shadow, (CX - 84, BOTTOM - 6), self.shadow)
        layer = self.orb.copy()
        if p['blush']:
            layer.paste(self.blush, (0, 0), self.blush)
        d = ImageDraw.Draw(layer)
        for kind in p['decor']:
            if kind in ('sweat', 'tear', 'zzz'):
                continue
            _decor(d, kind)
        q, eh = p['q'], p['eh']
        _eye(d, p['le'], CX - EYE_DX + p['shift'], EYE_Y + p['eye_dy'], q, eh)
        _eye(d, p['re'], CX + EYE_DX + p['shift'], EYE_Y + p['eye_dy'], q, eh)
        _mouth(d, p['mo'])
        for h in self.hearts:
            if h['age'] < 0:
                continue
            k = 0.45 + 0.55 * max(0.0, 1 - h['age'] / h['life'])      # 用变小代替变透明, 保持纯白
            heart = _heart_image(max(2, int(round(h['s'] * k))), WHITE)
            layer.paste(heart, (int(h['x'] - heart.width / 2), int(h['y'] - heart.height / 2)), heart)
        if (p['sx'], p['sy'], p['dx'], p['dy']) != (1.0, 1.0, 0, 0):
            sx, sy, dx, dy = p['sx'], p['sy'], p['dx'], p['dy']
            layer = layer.transform((W, H), Image.AFFINE,
                                    (1 / sx, 0, CX - (CX + dx) / sx, 0, 1 / sy, BOTTOM - (BOTTOM + dy) / sy),
                                    resample=Image.BILINEAR)
        img.paste(layer, (0, 0), layer)
        d = ImageDraw.Draw(img)
        for kind in p['decor']:
            if kind in ('sweat', 'tear', 'zzz'):
                _decor(d, kind, p.get('u', 0.0))
        filled = int(round(self.aff.score / Affinity.STEP))
        for i in range(5):
            heart = self.heart_on if i < filled else self.heart_off
            img.paste(heart, (0 + 17 * i, 4), heart)
        return img

    def _step_hearts(self, now):
        alive = []
        dt = min(max(now - self.last_t, 0.0), 0.1)
        self.last_t = now
        for h in self.hearts:
            if h['age'] < 0:
                h['age'] += dt
                alive.append(h)
                continue
            h['age'] += dt
            h['x'] += h['vx'] * dt
            h['y'] += h['vy'] * dt
            if h['age'] < h['life']:
                alive.append(h)
        self.hearts = alive

    def frame(self):
        """返回 (图片, 内容指纹). 先算姿态, 指纹没变就不重新渲染, 也不必刷屏."""
        now = time.monotonic()
        r = self.reaction
        if r and now - r['t0'] > r['dur']:
            self.reaction = r = None
        if r:
            u = (now - r['t0']) / r['dur']
            p = self._reaction(r, u)
            p['u'] = round(u, 2)
        else:
            p = self._idle(self.aff.level(), now)
        self._step_hearts(now)
        if self.speaking:
            TALK['on'] = True
            TALK['phase'] = (TALK['phase'] + 0.55) % (2 * math.pi)   # 约 4 次/秒开合
            p['mo'] = 'talk'
        else:
            TALK['on'] = False
        key = (repr(sorted((k, v) for k, v in p.items())), self.aff.score,
               repr([(round(h['x']), round(h['y']), round(h['age'], 2)) for h in self.hearts]))
        if key != self._key:
            self._img = self._render(p)
            self._key = key
        return self._img, key


# ---------------------------------------------------------------- HDMI 实时面板
# 面板运行在独立进程里: 主程序每秒发几次小数据包过来, 面板画图时不占用识别进程.
def _find_font():
    pats = ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
            '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
            '/usr/share/fonts/truetype/arphic/ukai.ttc', '/usr/share/fonts/truetype/wqy/*.ttc',
            'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf',
            '/System/Library/Fonts/PingFang.ttc']
    for pat in pats:
        hit = sorted(glob.glob(pat))
        if hit:
            return hit[0]
    return None


class StatusPanel:
    """在 X5 的 HDMI 桌面上开窗: 压力热图、能量曲线、实时识别结果和好感度."""
    PW, PH = 1280, 720
    WIN = 'X5 e-skin'

    def __init__(self):
        import cv2
        self.cv2 = cv2
        self.font_path = _find_font()
        self._fonts = {}

    def font(self, size):
        if size not in self._fonts:
            self._fonts[size] = (ImageFont.truetype(self.font_path, size) if self.font_path
                                 else ImageFont.load_default())
        return self._fonts[size]

    def _text(self, d, xy, s, size, fill=(30, 30, 30)):
        d.text(xy, s, font=self.font(size), fill=fill)

    def screen_size(self):
        try:
            out = subprocess.run(['xdotool', 'getdisplaygeometry'], capture_output=True,
                                 text=True, timeout=3).stdout.split()
            return int(out[0]), int(out[1])
        except Exception:
            return 1280, 720

    def compose(self, snap):
        img = Image.new('RGB', (self.PW, self.PH), (248, 246, 242))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, self.PW, 58), fill=ORANGE)
        self._text(d, (22, 11), '小蝎 · 电子皮肤实时识别', 30, (255, 255, 255))
        self._text(d, (1120, 15), 'RDK X5', 24, (255, 255, 255))

        # ---- 左: 压力热图
        hm = Image.new('RGB', (448, 448), (8, 10, 22))
        if snap.get('raw') and snap.get('thr'):
            v = np.frombuffer(base64.b64decode(snap['raw']), np.int16).reshape(32, 32)
            # 没碰到的地方深蓝, 刚过触发线时红, 再用力保持红
            v = np.clip(v.astype(np.float32) / max(float(snap['thr']), 1.0), 0, 1)
            heat = self.cv2.applyColorMap((v * 230).astype(np.uint8), self.cv2.COLORMAP_JET)
            hm = Image.fromarray(self.cv2.cvtColor(
                self.cv2.resize(heat, (448, 448), interpolation=self.cv2.INTER_LINEAR), self.cv2.COLOR_BGR2RGB))
        img.paste(hm, (26, 84))
        d.rectangle((26, 84, 474, 532), outline=(200, 200, 200))
        self._text(d, (26, 62), '压力分布 32×32（越红越用力）', 20)

        # ---- 左: 能量曲线
        gy = 590
        d.rectangle((26, gy, 474, gy + 100), fill=(255, 255, 255), outline=(200, 200, 200))
        e = np.asarray(snap.get('energy') or [], np.float32)
        lv = np.asarray(snap.get('levels') or [], np.float32)
        top = max(float(np.max(e)) if len(e) else 1.0, float(snap.get('thr') or 0) * 1.6, 1.0)
        if len(e) >= 2:
            d.line([(26 + 448 * i / (len(e) - 1), gy + 96 - 88 * min(float(x) / top, 1.0))
                    for i, x in enumerate(e)], fill=(255, 90, 0), width=3)
            d.line([(26 + 448 * i / (len(lv) - 1), gy + 96 - 88 * min(float(x) / top, 1.0))
                    for i, x in enumerate(lv)], fill=(60, 150, 235), width=2)
        label = '接触能量（橙）与触发线（蓝），最近 6 秒'
        d.rectangle((30, gy + 2, 30 + d.textlength(label, font=self.font(18)) + 6, gy + 26), fill=(255, 255, 255))
        self._text(d, (34, gy + 4), label, 18, (90, 90, 90))

        # ---- 右: 当前状态
        x = 520
        hist = snap.get('history') or []
        last = hist[-1] if hist else None
        fresh = last is not None and snap['now'] - last['t'] < 2.5
        if not snap.get('ready'):
            state, color, sub = '正在建立基线…', (120, 120, 120), '手离开皮肤，等几秒'
        elif snap.get('touching'):
            state, color, sub = '接触中 …', (60, 60, 60), '正在采集这一下动作'
        elif fresh and last is not None:
            state, color = '识别结果：' + GESTURES[last['label']], COLORS[last['label']]
            sub = '持续 %.2f 秒 · 判定用时 %.0f 毫秒' % (last['dur'], last['lat'])
        else:
            state, color, sub = '静置中', (40, 40, 40), ''
            if last is not None:
                sub = '上一次：%s  %s' % (GESTURES[last['label']],
                                         time.strftime('%H:%M:%S', time.localtime(last['t'])))
        d.rounded_rectangle((x, 70, self.PW - 20, 210), radius=18, fill=(255, 255, 255), outline=color, width=4)
        self._text(d, (x + 24, 84), state, 50, color)
        self._text(d, (x + 26, 156), sub, 24, (110, 110, 110))

        # ---- 右: 好感度
        y = 240
        score = int(snap.get('score', 0))
        lvn = 0 if score <= LOW_MAX else (2 if score >= HIGH_MIN else 1)
        self._text(d, (x, y), '好感度', 26)
        self._text(d, (x + 118, y - 6), '%d / 100' % score, 32, (214, 40, 90))
        self._text(d, (x + 290, y), '关系：%s' % LEVELS[lvn], 26, (214, 40, 90))
        if last is not None and fresh:
            dl = last['delta']
            self._text(d, (x + 500, y - 4), ('%+d' % dl) if dl else '不变', 30, COLORS[last['label']])
        bx0, bx1, by = x, self.PW - 20, y + 52
        d.rounded_rectangle((bx0, by, bx1, by + 30), radius=15, fill=(232, 230, 226))
        fillw = int((bx1 - bx0) * score / 100)
        if fillw > 8:
            d.rounded_rectangle((bx0, by, bx0 + fillw, by + 30), radius=15, fill=(255, 60, 0))
        for cut in (LOW_MAX, HIGH_MIN):
            xx = bx0 + int((bx1 - bx0) * cut / 100)
            d.line([(xx, by - 8), (xx, by + 38)], fill=(120, 120, 120), width=2)
        self._text(d, (x, by + 42), '抚摸 +4 · 拍打 −8 · 按压不变；掉电后保留', 18, (110, 110, 110))

        # ---- 右: 记录
        y = 392
        self._text(d, (x, y), '识别记录', 24)
        cnt = '累计 抚摸 %d · 拍打 %d · 按压 %d' % tuple(snap.get('counts') or [0, 0, 0])
        self._text(d, (self.PW - 20 - d.textlength(cnt, font=self.font(20)), y + 3), cnt, 20, (110, 110, 110))
        for i, ev in enumerate(reversed(hist[-7:])):
            yy = y + 38 + 34 * i
            if i == 0:
                d.rounded_rectangle((x - 6, yy - 5, self.PW - 20, yy + 28), radius=8, fill=(255, 236, 224))
            self._text(d, (x, yy), time.strftime('%H:%M:%S', time.localtime(ev['t'])), 22, (110, 110, 110))
            self._text(d, (x + 130, yy), GESTURES[ev['label']], 22, COLORS[ev['label']])
            self._text(d, (x + 250, yy), '%.2f s' % ev['dur'], 22, (110, 110, 110))
            self._text(d, (x + 380, yy), ('%+d' % ev['delta']) if ev['delta'] else '不变', 22, (110, 110, 110))
            self._text(d, (x + 480, yy), ('%d → %d' % (ev['score'] - ev['delta'], ev['score']))
                       if ev['delta'] else '%d' % ev['score'], 22, (110, 110, 110))
        self._text(d, (x, self.PH - 40), snap.get('foot') or '', 20, (110, 110, 110))
        return img

    def run(self):
        """子进程入口: 每行一个 JSON 快照. 窗口被关掉或没有桌面时直接退出."""
        cv2 = self.cv2
        sw, sh = self.screen_size()
        scale = min(1.0, (sw - 16) / self.PW, (sh - 64) / self.PH)
        size = (int(self.PW * scale), int(self.PH * scale))
        print('panel screen %dx%d, window %dx%d' % (sw, sh, size[0], size[1]), flush=True)
        cv2.namedWindow(self.WIN, cv2.WINDOW_AUTOSIZE)
        cv2.moveWindow(self.WIN, 8, 32)
        snap = {}
        while True:
            line = sys.stdin.readline()
            if not line:
                break                                   # 主程序退出
            try:
                snap = json.loads(line)
            except ValueError:
                continue
            frame = np.asarray(self.compose(snap))
            if scale < 1:
                frame = cv2.resize(frame, size, interpolation=cv2.INTER_AREA)
            cv2.imshow(self.WIN, cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))
            cv2.waitKey(1)


def panel_main():
    try:
        StatusPanel().run()
    except Exception as err:                            # 窗口被用户关掉 / 没有桌面
        print('panel exit:', repr(err)[:300], flush=True)


def _display_env():
    env = dict(os.environ)
    env.setdefault('DISPLAY', ':0')
    for cand in ('/home/sunrise/.Xauthority', '/var/run/lightdm/root/:0'):
        if os.path.exists(cand):
            env.setdefault('XAUTHORITY', cand)
            break
    return env


class PanelFeed:
    """识别进程这一侧: 把快照写成一行 JSON 发给面板进程, 发不动就自动放弃."""

    def __init__(self):
        import base64
        self._b64 = base64
        self.proc = None
        try:
            self.proc = subprocess.Popen(
                [sys.executable, '-u', str(Path(__file__).resolve()), '--panel'],
                stdin=subprocess.PIPE, env=_display_env())
        except Exception as err:
            print('panel unavailable:', repr(err)[:200], flush=True)

    @property
    def ok(self):
        return self.proc is not None

    def push(self, snap):
        if self.proc is None:
            return
        try:
            self.proc.stdin.write(json.dumps(snap).encode() + b'\n')
            self.proc.stdin.flush()
        except Exception as err:
            print('panel feed stopped:', repr(err)[:200], flush=True)
            self.proc = None


def snapshot(eng, latest, history, aff, energy, levels, foot):
    """把识别进程的状态整理成面板要的数据包. 做的都是小数组运算, 约 1 毫秒."""
    raw, base = latest.get('raw'), getattr(eng, 'base', None)
    pkt = None
    if raw is not None and base is not None:
        pkt = np.clip(raw - base, 0, 30000).astype(np.int16).tobytes()
    return dict(raw=pkt, thr=float(eng.thr) if eng.ready else 0.0, ready=bool(eng.ready),
                touching=bool(eng.in_event), score=aff.score, counts=list(aff.counts),
                history=list(history)[-7:], energy=list(energy), levels=list(levels),
                foot=foot(), now=time.time())


def start_feeder(eng, latest, history, aff, foot, hz=8.0):
    """启动面板进程和一个轻量发送线程. 返回 PanelFeed (不可用时为 None), 用 .ok 查询状态."""
    feed = PanelFeed()
    if not feed.ok:
        return None
    energy, levels = deque(maxlen=48), deque(maxlen=48)
    def run():
        mark = 0.0
        while True:
            time.sleep(1 / hz)
            now = time.monotonic()
            energy.append(float(eng.ehist[-1]) if len(eng.ehist) else 0.0)
            levels.append(float(eng.thr) if eng.ready else 0.0)
            if now - mark < 0.2:                       # 面板每次最多 5 张/秒, 其余只采样
                continue
            mark = now
            snap = snapshot(eng, latest, history, aff, energy, levels, foot)
            if snap['raw'] is not None:
                snap['raw'] = base64.b64encode(snap['raw']).decode()
            feed.push(snap)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    return feed


if __name__ == '__main__' and '--panel' in sys.argv:
    panel_main()
