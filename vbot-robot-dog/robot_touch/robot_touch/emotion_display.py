"""表情显示：全屏窗口，用矢量绘制表情，不依赖图片素材。

为什么自己画而不是切图：
  * 不用准备素材，改表情只要改参数
  * 能做平滑过渡（眨眼、嘴角渐变），比硬切图片生动
  * 表情数量可以随便加

用法：
  python3 -m robot_touch.emotion_display            # 全屏
  python3 -m robot_touch.emotion_display --windowed # 窗口模式，调试用
"""
from __future__ import annotations

import argparse
import math
import os
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import cairo  # noqa: E402


# ---------------------------------------------------------------- 表情定义


@dataclass
class Face:
    """一张表情的全部参数。数值都在 0~1 或 -1~1 之间，便于插值。"""

    eye_open: float = 1.0      # 眼睛张开程度，0 闭合
    eye_scale: float = 1.0     # 眼睛大小
    pupil_dx: float = 0.0      # 瞳孔水平偏移，-1 左 / 1 右
    pupil_dy: float = 0.0      # 瞳孔垂直偏移
    brow_raise: float = 0.0    # 眉毛抬起，-1 皱眉
    mouth_curve: float = 0.3   # 嘴角弧度，1 上扬 / -1 下撇
    mouth_open: float = 0.0    # 嘴巴张开
    mouth_width: float = 1.0   # 嘴巴宽度
    blush: float = 0.0         # 腮红强度
    tear: float = 0.0          # 眼泪
    sweat: float = 0.0         # 汗滴
    sparkle: float = 0.0       # 眼睛高光

    def lerp(self, other: "Face", t: float) -> "Face":
        """在两张表情之间插值，t=0 是自己，t=1 是 other。"""
        t = max(0.0, min(1.0, t))
        out = Face()
        for k in self.__dataclass_fields__:
            a = getattr(self, k)
            b = getattr(other, k)
            setattr(out, k, a + (b - a) * t)
        return out


FACES: Dict[str, Face] = {
    # 中性：默认待机
    "neutral": Face(eye_open=1.0, mouth_curve=0.25),
    # 开心：眯眼 + 上扬嘴角
    "happy": Face(eye_open=0.75, mouth_curve=1.0, mouth_open=0.35, sparkle=0.6),
    # 惊讶：睁大眼 + 张嘴
    "surprised": Face(eye_open=1.0, eye_scale=1.35, mouth_curve=0.0, mouth_open=0.9, brow_raise=0.8),
    # 害羞：脸红 + 眼睛看下面
    "shy": Face(eye_open=0.55, pupil_dy=0.6, mouth_curve=0.4, mouth_width=0.7, blush=1.0),
    # 放松：闭眼 + 微笑
    "relaxed": Face(eye_open=0.12, mouth_curve=0.7, blush=0.3),
    # 好奇：歪头看 + 一边眉毛抬起
    "curious": Face(eye_open=1.0, eye_scale=1.15, pupil_dx=0.7, brow_raise=0.5, mouth_curve=0.1, mouth_open=0.2),
    # 眨眼（过渡用）
    "blink": Face(eye_open=0.0, mouth_curve=0.3),
    # 困
    "sleepy": Face(eye_open=0.35, mouth_curve=-0.1, mouth_open=0.3, brow_raise=-0.3),
    # 难过
    "sad": Face(eye_open=0.7, brow_raise=-0.8, mouth_curve=-0.9, tear=0.8),
}


# ---------------------------------------------------------------- 绘制


class FacePainter:
    """用 cairo 画一张脸。坐标系归一化到 [-1, 1]，方便适配任意分辨率。"""

    BG = (0.06, 0.07, 0.10)
    FACE = (0.16, 0.19, 0.26)
    FEATURE = (0.55, 0.92, 1.0)
    BLUSH = (1.0, 0.45, 0.55)
    TEAR = (0.5, 0.8, 1.0)

    def __init__(self) -> None:
        self._blink_at = time.time()
        self._blink_phase = 0.0

    def _auto_blink(self, face: Face) -> Face:
        """每隔几秒自动眨一次眼，让待机不呆板。"""
        now = time.time()
        period = 4.2
        t = (now - self._blink_at) % period
        # 眨眼持续 0.18s
        if t < 0.18:
            k = math.sin(t / 0.18 * math.pi)
            return face.lerp(FACES["blink"], k)
        return face

    def paint(self, ctx: cairo.Context, w: int, h: int, face: Face) -> None:
        face = self._auto_blink(face)

        # 背景
        ctx.set_source_rgb(*self.BG)
        ctx.paint()

        # 以短边为基准做归一化，保证任何比例下脸都不变形
        r = min(w, h) * 0.42
        ctx.save()
        ctx.translate(w / 2.0, h / 2.0)
        ctx.scale(r, r)

        self._draw_face_plate(ctx)
        self._draw_eyes(ctx, face)
        self._draw_brows(ctx, face)
        self._draw_mouth(ctx, face)
        self._draw_extras(ctx, face)

        ctx.restore()

    # ------------------------------------------------------------ 部件

    def _draw_face_plate(self, ctx: cairo.Context) -> None:
        ctx.arc(0, 0, 1.0, 0, 2 * math.pi)
        ctx.set_source_rgb(*self.FACE)
        ctx.fill()
        ctx.arc(0, 0, 1.0, 0, 2 * math.pi)
        ctx.set_source_rgba(*self.FEATURE, 0.25)
        ctx.set_line_width(0.02)
        ctx.stroke()

    def _draw_eyes(self, ctx: cairo.Context, face: Face) -> None:
        ex, ey = 0.36, -0.12
        ew = 0.20 * face.eye_scale
        eh = 0.26 * face.eye_scale * max(face.eye_open, 0.02)

        for side in (-1, 1):
            ctx.save()
            ctx.translate(side * ex, ey)

            if face.eye_open < 0.2:
                # 闭眼：画一条弧线
                ctx.set_source_rgb(*self.FEATURE)
                ctx.set_line_width(0.035)
                ctx.set_line_cap(cairo.LINE_CAP_ROUND)
                ctx.move_to(-ew, 0)
                ctx.curve_to(-ew * 0.5, eh * 0.9 + 0.05, ew * 0.5, eh * 0.9 + 0.05, ew, 0)
                ctx.stroke()
            else:
                # 眼白（这里是纯色椭圆）
                ctx.save()
                ctx.scale(ew, eh)
                ctx.arc(0, 0, 1.0, 0, 2 * math.pi)
                ctx.restore()
                ctx.set_source_rgb(*self.FEATURE)
                ctx.fill()

                # 瞳孔
                ctx.save()
                ctx.scale(ew, eh)
                ctx.arc(face.pupil_dx * 0.35, face.pupil_dy * 0.35, 0.52, 0, 2 * math.pi)
                ctx.restore()
                ctx.set_source_rgb(*self.BG)
                ctx.fill()

                # 高光
                if face.sparkle > 0.01:
                    ctx.arc(face.pupil_dx * 0.2 + ew * 0.22, face.pupil_dy * 0.2 - eh * 0.3,
                            0.045 * face.sparkle + 0.01, 0, 2 * math.pi)
                    ctx.set_source_rgba(1, 1, 1, 0.9 * face.sparkle)
                    ctx.fill()

            ctx.restore()

    def _draw_brows(self, ctx: cairo.Context, face: Face) -> None:
        if abs(face.brow_raise) < 0.02:
            return
        ex, ey = 0.36, -0.46 - face.brow_raise * 0.10
        ctx.set_source_rgba(*self.FEATURE, 0.9)
        ctx.set_line_width(0.04)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        for side in (-1, 1):
            tilt = -side * face.brow_raise * 0.10
            ctx.move_to(side * ex - 0.14, ey + tilt)
            ctx.line_to(side * ex + 0.14, ey - tilt)
            ctx.stroke()

    def _draw_mouth(self, ctx: cairo.Context, face: Face) -> None:
        ctx.save()
        ctx.translate(0, 0.42)
        w = 0.34 * face.mouth_width
        curve = face.mouth_curve * 0.20
        opn = face.mouth_open * 0.22

        ctx.set_source_rgb(*self.FEATURE)
        ctx.set_line_width(0.05)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)

        if opn > 0.02:
            # 张嘴：画一个填充的形状
            ctx.move_to(-w, 0)
            ctx.curve_to(-w * 0.5, curve + opn, w * 0.5, curve + opn, w, 0)
            ctx.curve_to(w * 0.5, curve - opn * 0.6, -w * 0.5, curve - opn * 0.6, -w, 0)
            ctx.close_path()
            ctx.set_source_rgba(*self.FEATURE, 0.85)
            ctx.fill()
        else:
            ctx.move_to(-w, 0)
            ctx.curve_to(-w * 0.5, curve, w * 0.5, curve, w, 0)
            ctx.stroke()
        ctx.restore()

    def _draw_extras(self, ctx: cairo.Context, face: Face) -> None:
        # 腮红
        if face.blush > 0.01:
            for side in (-1, 1):
                ctx.save()
                ctx.translate(side * 0.56, 0.22)
                ctx.scale(0.16, 0.09)
                ctx.arc(0, 0, 1.0, 0, 2 * math.pi)
                ctx.restore()
                ctx.set_source_rgba(*self.BLUSH, 0.55 * face.blush)
                ctx.fill()

        # 眼泪
        if face.tear > 0.01:
            for side in (-1, 1):
                ctx.save()
                ctx.translate(side * 0.36, 0.10)
                ctx.move_to(0, -0.06)
                ctx.curve_to(0.05, 0.02, 0.05, 0.09, 0, 0.09)
                ctx.curve_to(-0.05, 0.09, -0.05, 0.02, 0, -0.06)
                ctx.restore()
                ctx.set_source_rgba(*self.TEAR, 0.85 * face.tear)
                ctx.fill()

        # 汗滴
        if face.sweat > 0.01:
            ctx.save()
            ctx.translate(0.72, -0.42)
            ctx.move_to(0, -0.08)
            ctx.curve_to(0.06, 0.02, 0.06, 0.10, 0, 0.10)
            ctx.curve_to(-0.06, 0.10, -0.06, 0.02, 0, -0.08)
            ctx.restore()
            ctx.set_source_rgba(*self.TEAR, 0.8 * face.sweat)
            ctx.fill()


# ---------------------------------------------------------------- 窗口


class EmotionWindow(Gtk.Window):
    """全屏表情窗口。

    表情切换走队列 + GLib.idle_add，保证跨线程安全：
    传感器线程只管往队列里塞，GTK 主循环负责取。
    """

    def __init__(self, fullscreen: bool = True, fade: float = 0.28) -> None:
        super().__init__(title="robot-emotion")
        self._painter = FacePainter()
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._current = FACES["neutral"]
        self._target = FACES["neutral"]
        self._name = "neutral"
        self._fade = max(fade, 0.01)
        self._t0 = time.time()
        self._from = FACES["neutral"]

        self._da = Gtk.DrawingArea()
        self._da.connect("draw", self._on_draw)
        self.add(self._da)

        if fullscreen:
            self.fullscreen()
        self.set_app_paintable(True)
        self.connect("delete-event", Gtk.main_quit)
        self.connect("key-press-event", self._on_key)

    # ------------------------------------------------------------ 对外

    def set_emotion(self, name: str) -> None:
        """线程安全：可以从任意线程调用。"""
        self._queue.put(name)

    @property
    def current(self) -> str:
        return self._name

    # ------------------------------------------------------------ 内部

    def _on_key(self, _widget, event) -> bool:
        """调试：数字键直接切表情，q 退出。"""
        key = event.keyval
        if key == ord("q"):
            Gtk.main_quit()
            return True
        names = list(FACES)
        idx = key - ord("1")
        if 0 <= idx < len(names):
            self.set_emotion(names[idx])
            return True
        return False

    def _on_draw(self, _widget, ctx: cairo.Context) -> bool:
        alloc = self._da.get_allocation()
        self._painter.paint(ctx, alloc.width, alloc.height, self._current)
        return False

    def _tick(self) -> bool:
        # 取新表情
        try:
            while True:
                name = self._queue.get_nowait()
                if name in FACES and name != self._name:
                    self._from = self._current
                    self._target = FACES[name]
                    self._name = name
                    self._t0 = time.time()
                    print(f"[emotion] -> {name}", flush=True)
        except queue.Empty:
            pass

        # 插值过渡
        t = (time.time() - self._t0) / self._fade
        self._current = self._from.lerp(self._target, t)
        self._da.queue_draw()
        return True

    def run(self) -> None:
        GLib.timeout_add(33, self._tick)  # ~30 fps
        self.show_all()
        Gtk.main()


# ---------------------------------------------------------------- 入口


def main() -> int:
    ap = argparse.ArgumentParser(description="表情显示")
    ap.add_argument("--windowed", action="store_true", help="窗口模式，不全屏")
    ap.add_argument("--demo", action="store_true", help="自动轮播所有表情")
    args = ap.parse_args()

    win = EmotionWindow(fullscreen=not args.windowed)

    if args.demo:
        def rotator() -> None:
            names = [n for n in FACES if n != "blink"]
            i = 0
            while True:
                time.sleep(1.6)
                win.set_emotion(names[i % len(names)])
                i += 1

        threading.Thread(target=rotator, daemon=True).start()

    win.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
