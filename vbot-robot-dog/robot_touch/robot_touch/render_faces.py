"""把 8 种表情渲染成 PNG，用于预览和确认效果。

不依赖显示器，SSH 里就能跑，方便在没接屏幕时检查表情画得对不对。

用法：
  python3 -m robot_touch.render_faces --out /tmp/faces
  python3 -m robot_touch.render_faces --out /tmp/faces --size 512 --sheet
"""
from __future__ import annotations

import argparse
import os
from typing import List

import cairo

from .emotion_display import FACES, FacePainter


def render_face(name: str, size: int = 512) -> cairo.ImageSurface:
    """渲染单个表情到 ImageSurface。"""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    ctx = cairo.Context(surf)
    FacePainter().paint(ctx, size, size, FACES[name])
    return surf


def render_sheet(names: List[str], cell: int = 320, cols: int = 4) -> cairo.ImageSurface:
    """把所有表情拼成一张总览图。

    注意：不能在一个 context 里循环调 painter.paint()——它内部用 ctx.paint()
    铺背景，会把整个画布重置，前面画好的表情全被清掉。
    所以每个表情先渲染到独立 surface，再贴到总览图上。
    """
    rows = (len(names) + cols - 1) // cols
    sheet = cairo.ImageSurface(cairo.FORMAT_ARGB32, cell * cols, cell * rows)
    ctx = cairo.Context(sheet)

    for i, name in enumerate(names):
        r, c = divmod(i, cols)
        face = render_face(name, cell)
        ctx.save()
        ctx.set_source_surface(face, c * cell, r * cell)
        ctx.paint()
        # 标注名字
        ctx.set_source_rgb(0.9, 0.95, 1.0)
        ctx.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(cell * 0.075)
        ext = ctx.text_extents(name)
        ctx.move_to(c * cell + (cell - ext.width) / 2, r * cell + cell * 0.95)
        ctx.show_text(name)
        ctx.restore()
    return sheet


def main() -> int:
    ap = argparse.ArgumentParser(description="渲染表情预览图")
    ap.add_argument("--out", default="/tmp/faces", help="输出目录")
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--sheet", action="store_true", help="额外生成一张总览图")
    args = ap.parse_args()

    os.makedirs(args.out, exist_ok=True)
    names = [n for n in FACES if n != "blink"]

    for name in names:
        surf = render_face(name, args.size)
        path = os.path.join(args.out, f"{name}.png")
        surf.write_to_png(path)
        print(f"  {path}")

    if args.sheet:
        surf = render_sheet(names, cell=320, cols=4)
        path = os.path.join(args.out, "_sheet.png")
        surf.write_to_png(path)
        print(f"  {path}  (总览)")

    print(f"\n共 {len(names)} 个表情 -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
