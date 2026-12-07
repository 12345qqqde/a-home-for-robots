#!/usr/bin/env python3
# roboeyes_x5.py —— 小蝎双眼（移植 FluxGarage RoboEyes 原版画法）
# 跑在 RDK X5 上，直接刷 ILI9341 横屏 320x240。
#
# 画法核心（照搬 RoboEyes 原版，这才是它好看的原因）：
#   眼睛 = 实心圆角矩形；瞳孔不是画的，而是用「背景色三角形」从眼睛上
#   切出来的（困=顶部切、生气=顶部反向切、开心=底部切），所以眼形自然生动。
#   所有状态切换都做平滑 tweening（current=(current+next)/2）。
#
# 依赖：spidev, numpy, Pillow, Hobot.GPIO（X5 自带）。
# 用法：
#   python3 roboeyes_x5.py                 # 自动随机切换 mood
#   python3 roboeyes_x5.py --mood happy    # 固定：default/tired/angry/happy
#   python3 roboeyes_x5.py --bg black      # 底色：black(纯黑) / white(纯白)
import time
import random
import argparse
import spidev
import numpy as np
import Hobot.GPIO as GPIO
from PIL import Image, ImageDraw

# ---- 屏脚位（沿用跑通的配置）----
DC_PIN, RST_PIN = 16, 18
W, H = 320, 240
MADCTL = 0x28

# ---- 底色主题（极简：纯黑 / 纯白）----
BG_THEMES = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
}
MAIN_THEMES = {
    "black": (235, 245, 255),   # 纯黑底上偏冷的近白
    "white": (15, 20, 30),      # 纯白底上近黑的墨色
}


class ILI9341:
    def __init__(self):
        self.spi = spidev.SpiDev()
        self.spi.open(1, 1)   # CS 接 24 号针 = SPI1_CSN1
        self.spi.max_speed_hz = 24000000
        self.spi.mode = 0
        GPIO.setwarnings(False)
        GPIO.setmode(GPIO.BOARD)
        GPIO.setup(DC_PIN, GPIO.OUT)
        GPIO.setup(RST_PIN, GPIO.OUT)
        GPIO.output(RST_PIN, 1); time.sleep(0.05)
        GPIO.output(RST_PIN, 0); time.sleep(0.02)
        GPIO.output(RST_PIN, 1); time.sleep(0.15)
        self.init()

    def cmd(self, c, d=None):
        GPIO.output(DC_PIN, 0)
        self.spi.writebytes([c])
        if d:
            GPIO.output(DC_PIN, 1)
            self.spi.writebytes(d)

    def init(self):
        self.cmd(0x01); time.sleep(0.15)
        for c, d in ((0xCF, [0x00, 0xC1, 0x30]), (0xED, [0x64, 0x03, 0x12, 0x81]),
                     (0xE8, [0x85, 0x00, 0x78]), (0xCB, [0x39, 0x2C, 0x00, 0x34, 0x02]),
                     (0xF7, [0x20]), (0xEA, [0x00, 0x00]), (0xC0, [0x23]), (0xC1, [0x10]),
                     (0xC5, [0x3E, 0x28]), (0xC7, [0x86]), (0x36, [MADCTL]), (0x3A, [0x55]),
                     (0xB1, [0x00, 0x18]), (0xB6, [0x08, 0x82, 0x27]), (0xF2, [0x00]), (0x26, [0x01]),
                     (0xE0, [0x0F, 0x31, 0x2B, 0x0C, 0x0E, 0x08, 0x4E, 0xF1, 0x37, 0x07, 0x10, 0x03, 0x0E, 0x09, 0x00]),
                     (0xE1, [0x00, 0x0E, 0x14, 0x03, 0x11, 0x07, 0x31, 0xC1, 0x48, 0x08, 0x0F, 0x0C, 0x31, 0x36, 0x0F])):
            self.cmd(c, d)
        self.cmd(0x11); time.sleep(0.12)
        self.cmd(0x29)

    def _window(self, x0, y0, x1, y1):
        self.cmd(0x2A, [x0 >> 8, x0 & 0xFF, (x1 - 1) >> 8, (x1 - 1) & 0xFF])
        self.cmd(0x2B, [y0 >> 8, y0 & 0xFF, (y1 - 1) >> 8, (y1 - 1) & 0xFF])
        self.cmd(0x2C)

    @staticmethod
    def _to565(img):
        a = np.asarray(img, dtype=np.uint16)
        v = ((a[:, :, 0] & 0xF8) << 8) | ((a[:, :, 1] & 0xFC) << 3) | (a[:, :, 2] >> 3)
        return v.astype(">u2").tobytes()

    def blit(self, img):
        buf = self._to565(img)
        self._window(0, 0, W, H)
        GPIO.output(DC_PIN, 1)
        for off in range(0, len(buf), 4096):
            self.spi.writebytes2(buf[off:off + 4096])

    def close(self):
        self.spi.close()
        GPIO.cleanup()


# =====================================================================
#  RoboEyes 移植：一只眼睛的状态 + 平滑 tweening
# =====================================================================
class RoboEyes:
    def __init__(self, bg=(0, 0, 0), main=(235, 245, 255)):
        self.bg = bg
        self.main = main

        # 眼睛默认尺寸（放大到 320x240 屏）
        self.eyeW_default = 88
        self.eyeH_default = 88
        self.borderR_default = 22
        self.space_default = 30

        self.eyeW_current = self.eyeW_default
        self.eyeH_current = 1          # 从闭眼开始，会自然睁开
        self.eyeH_next = self.eyeH_default
        self.eyeW_next = self.eyeW_default
        self.borderR_current = self.borderR_default
        self.borderR_next = self.borderR_default

        # 眼睛坐标（左眼）
        total = self.eyeW_default * 2 + self.space_default
        self.eyeLx = (W - total) // 2
        self.eyeLx_next = self.eyeLx
        # 右眼坐标严格跟随左眼
        self.eyeRx = self.eyeLx + self.eyeW_default + self.space_default
        # 垂直中心：左右眼共用，眨眼时保持水平
        self.v_center = H / 2
        self.v_center_next = H / 2

        # mood 状态
        self.tired = 0
        self.angry = 0
        self.happy = 0
        self.curious = 1

        # 眼睑
        self.eyelid_tired = 0.0
        self.eyelid_angry = 0.0
        self.happy_bottom = 0.0

        # 动画计时
        self.blink_timer = time.time() + random.uniform(1.5, 4)
        self.blink_interval = 2.0
        self.blink_variation = 2.0
        self.idle_timer = time.time() + random.uniform(1, 3)
        self.idle_interval = 2.0
        self.idle_variation = 2.0
        self.confused = 0
        self.confused_timer = 0.0
        self.laugh = 0
        self.laugh_timer = 0.0
        self.confused_toggle = True
        self.laugh_toggle = True
        self.h_flicker = 0
        self.v_flicker = 0
        self.h_alt = False
        self.v_alt = False
        self.sweat = 0
        self._sweat = []

    def set_mood(self, mood):
        self.tired = self.angry = self.happy = 0
        if mood == "tired":
            self.tired = 1
        elif mood == "angry":
            self.angry = 1
        elif mood == "happy":
            self.happy = 1

    def anim_confused(self):
        self.confused = 1
        self.confused_toggle = True

    def anim_laugh(self):
        self.laugh = 1
        self.laugh_toggle = True

    def set_sweat(self, on):
        self.sweat = on

    def _screen_x_constraint(self):
        return W - self.eyeW_current - self.space - self.eyeW_current

    def _screen_y_constraint(self):
        return H - self.eyeH_default

    # ---- 每帧更新 + 绘制 ----
    def update(self, d):
        eyeW_d = self.eyeW_default
        eyeH_d = self.eyeH_default

        # 自动眨眼
        now = time.time()
        if now >= self.blink_timer:
            self.eyeH_next = 1
            self.blink_timer = now + self.blink_interval + random.random() * self.blink_variation
        # 睁眼
        if self.eyeH_current <= 2:
            self.eyeH_next = eyeH_d

        # idle：随机移动眼睛位置
        if now >= self.idle_timer:
            self.eyeLx_next = random.randint(0, self._screen_x_constraint())
            self.v_center_next = random.randint(self.eyeH_default // 2, H - self.eyeH_default // 2)
            self.idle_timer = now + self.idle_interval + random.random() * self.idle_variation

        # confused / laugh 抖动
        if self.confused:
            if self.confused_toggle:
                self.h_flicker = 20
                self.confused_timer = now
                self.confused_toggle = False
            elif now >= self.confused_timer + 0.5:
                self.h_flicker = 0
                self.confused_toggle = True
                self.confused = 0
        if self.laugh:
            if self.laugh_toggle:
                self.v_flicker = 5
                self.laugh_timer = now
                self.laugh_toggle = False
            elif now >= self.laugh_timer + 0.5:
                self.v_flicker = 0
                self.laugh_toggle = True
                self.laugh = 0

        # curious：转到最左/最右时外侧眼拉长
        h_offset = 0
        if self.curious:
            if self.eyeLx_next <= 10:
                h_offset = 8
            elif self.eyeLx_next + self.eyeW_current + self.space_default >= W - self.eyeW_current - 10:
                h_offset = 8

        # 高度 tweening（含 blink 闭眼 + curious 拉长）
        self.eyeH_current = (self.eyeH_current + self.eyeH_next + h_offset) / 2

        # 宽度 tweening
        self.eyeW_current = (self.eyeW_current + self.eyeW_next) / 2
        self.space = self.space_default

        # 水平 tweening：右眼严格跟随左眼
        self.eyeLx = (self.eyeLx + self.eyeLx_next) / 2
        self.eyeRx = self.eyeLx + self.eyeW_current + self.space

        # 垂直中心 tweening：左右眼共用同一中心，眨眼时保持水平
        self.v_center = (self.v_center + self.v_center_next) / 2

        # 水平抖动偏移（confused）
        if self.h_flicker:
            dx = self.h_flicker if self.h_alt else -self.h_flicker
            self.eyeLx += dx; self.eyeRx += dx
            self.h_alt = not self.h_alt

        # border radius tweening
        self.borderR_current = (self.borderR_current + self.borderR_next) / 2

        # mood 眼睑目标值
        tired_next = self.eyeH_current / 2 if self.tired else 0
        angry_next = self.eyeH_current / 2 if self.angry else 0
        happy_next = self.eyeH_current / 2 if self.happy else 0
        self.eyelid_tired = (self.eyelid_tired + tired_next) / 2
        self.eyelid_angry = (self.eyelid_angry + angry_next) / 2
        self.happy_bottom = (self.happy_bottom + happy_next) / 2

        # ---- 实际绘制（PIL）----
        Lx = int(self.eyeLx); Rx = int(self.eyeRx)
        Lw = int(self.eyeW_current); Lh = int(self.eyeH_current)
        Rw = Lw; Rh = Lh
        br = int(self.borderR_current)
        v_shift = 0
        if self.v_flicker:
            v_shift = self.v_flicker if self.v_alt else -self.v_flicker
            self.v_alt = not self.v_alt
        Ly = int(self.v_center - Lh / 2) + v_shift
        Ry = int(self.v_center - Rh / 2) + v_shift

        # 实心圆角矩形眼睛
        self._round_rect(d, Lx, Ly, Lx + Lw, Ly + Lh, br, self.main)
        self._round_rect(d, Rx, Ry, Rx + Rw, Ry + Rh, br, self.main)

        # 困倦：顶部用背景色三角形切
        if self.eyelid_tired > 0.5:
            t = int(self.eyelid_tired)
            d.polygon([(Lx, Ly - 1), (Lx + Lw, Ly - 1), (Lx, Ly + t - 1)], fill=self.bg)
            d.polygon([(Rx, Ry - 1), (Rx + Rw, Ry - 1), (Rx + Rw, Ry + t - 1)], fill=self.bg)

        # 生气：顶部反向切（内高外低）
        if self.eyelid_angry > 0.5:
            t = int(self.eyelid_angry)
            d.polygon([(Lx, Ly - 1), (Lx + Lw, Ly - 1), (Lx + Lw, Ly + t - 1)], fill=self.bg)
            d.polygon([(Rx, Ry - 1), (Rx + Rw, Ry - 1), (Rx, Ry + t - 1)], fill=self.bg)

        # 开心：底部用背景色圆角矩形切，形成下弯月牙
        if self.happy_bottom > 0.5:
            off = int(self.happy_bottom)
            self._round_rect(d, Lx - 1, Ly + Lh - off + 1, Lx + Lw + 1, Ly + Lh + eyeH_d, br, self.bg)
            self._round_rect(d, Rx - 1, Ry + Rh - off + 1, Rx + Rw + 1, Ry + Rh + eyeH_d, br, self.bg)

        # 流汗
        if self.sweat:
            self._draw_sweat(d)

    def _round_rect(self, d, x0, y0, x1, y1, r, fill):
        d.rounded_rectangle([x0, y0, x1, y1], radius=r, fill=fill)

    def _draw_sweat(self, d):
        if not self._sweat:
            for _ in range(3):
                self._sweat.append({
                    "x0": random.randint(0, W - 10),
                    "y": 2.0, "ymax": random.randint(10, 20),
                    "w": 1.0, "h": 2.0, "phase": "grow",
                })
        for s in self._sweat:
            if s["y"] <= s["ymax"]:
                s["y"] += 0.5
            else:
                s.update(x0=random.randint(0, W - 10), y=2.0,
                         ymax=random.randint(10, 20), w=1.0, h=2.0, phase="grow")
            if s["y"] <= s["ymax"] / 2:
                s["w"] += 0.5; s["h"] += 0.5
            else:
                s["w"] -= 0.1; s["h"] -= 0.5
            self._round_rect(d, int(s["x0"] - s["w"] / 2), int(s["y"]),
                             int(s["x0"] - s["w"] / 2 + s["w"]),
                             int(s["y"] + s["h"]), 3, self.main)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mood", default=None, choices=["default", "tired", "angry", "happy"])
    ap.add_argument("--bg", default="black", choices=list(BG_THEMES.keys()))
    ap.add_argument("--confused", action="store_true", help="启动时播一次困惑动画")
    ap.add_argument("--laugh", action="store_true", help="启动时播一次大笑动画")
    ap.add_argument("--sweat", action="store_true", help="开启流汗")
    ap.add_argument("--seconds", type=int, default=0)
    args = ap.parse_args()

    bg = BG_THEMES[args.bg]
    main_color = MAIN_THEMES[args.bg]

    lcd = ILI9341()
    eyes = RoboEyes(bg=bg, main=main_color)

    if args.mood:
        eyes.set_mood(args.mood)
    if args.confused:
        eyes.anim_confused()
    if args.laugh:
        eyes.anim_laugh()
    if args.sweat:
        eyes.set_sweat(True)

    moods = ["default", "tired", "angry", "happy"]
    cur_mood = args.mood or "default"
    mood_t = time.time()

    t0 = time.time()
    n = 0
    try:
        while True:
            t = time.time() - t0
            if args.seconds and t >= args.seconds:
                break

            # 不固定 mood 时，随机切换
            if not args.mood and time.time() - mood_t > random.uniform(5, 9):
                cur_mood = random.choice(moods)
                eyes.set_mood(cur_mood)
                mood_t = time.time()

            img = Image.new("RGB", (W, H), bg)
            d = ImageDraw.Draw(img)
            eyes.update(d)
            lcd.blit(img)
            n += 1
            time.sleep(0.03)
    finally:
        dt = time.time() - t0
        if dt > 0:
            print(f"RoboEyes：{n} 帧 / {dt:.1f}s = {n/dt:.1f} fps（mood={cur_mood}，底色={args.bg}）")
        lcd.close()


if __name__ == "__main__":
    main()
