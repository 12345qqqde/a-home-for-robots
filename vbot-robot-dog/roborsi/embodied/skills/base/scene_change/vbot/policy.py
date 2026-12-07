"""读校验：前后两帧画面比对，判断场景是否变化（有人移动等）。

只读，不产生任何运动。用于"我没在现场，怎么确认现场有没有变化"。

args:
    wait_s: 1.5     两帧间隔秒
    channel: 0      相机通道（0左目 1右目）
    width/height: 960/540
    threshold: 0.02 判定为"有变化"的像素比例阈值
"""
from __future__ import annotations

import time

from ..._common import fail, ok, get_sdk

DIFF_W, DIFF_H = 160, 90


def _small(img):
    """降采样到 (DIFF_H, DIFF_W, 3)，保留彩色。

    必须保留彩色：实测灰度和会把蓝色人和灰墙压成同一亮度，
    差异被抹平导致漏检（原始差异 6.5% → 灰度后 0.6%）。
    """
    import numpy as np

    a = np.asarray(img)
    if a.ndim == 2:
        a = np.stack([a] * 3, axis=2)
    a = a[:, :, :3].astype(np.float32)
    h, w = a.shape[:2]
    if h == 0 or w == 0:
        raise ValueError("空图")
    sy = max(1, h // DIFF_H)
    sx = max(1, w // DIFF_W)
    hh, ww = (h // sy) * sy, (w // sx) * sx
    return a[:hh, :ww].reshape(hh // sy, sy, ww // sx, sx, 3).mean(axis=(1, 3))


def _gray(img_small):
    import numpy as np

    return img_small.mean(axis=2)


def _hist(gray):
    """32 档灰度直方图（归一化），作为整体亮度偏移的辅助信号。"""
    import numpy as np

    h, _ = np.histogram(gray, bins=32, range=(0, 255))
    h = h.astype(np.float32)
    m = h.sum()
    return h / m if m > 0 else h


def dispatch_runtime(state, args):
    sdk = get_sdk(state)
    try:
        wait_s = float(args.get("wait_s", 1.5) or 1.5)
    except (TypeError, ValueError):
        wait_s = 1.5
    wait_s = max(0.5, min(wait_s, 10.0))
    ch = int(args.get("channel", 0) or 0)
    w = int(args.get("width", 960) or 960)
    h = int(args.get("height", 540) or 540)
    thr = float(args.get("threshold", 0.02) or 0.02)

    img_a = sdk.camera_jpeg(channel=ch, width=w, height=h)
    if img_a is None:
        return fail(state, "第一帧取图失败（相机不可用）")
    n_a, s_a = 0, 0.0
    try:
        n_a, s_a = sdk.detect_persons(img_a)
    except Exception:
        pass

    time.sleep(wait_s)

    img_b = sdk.camera_jpeg(channel=ch, width=w, height=h)
    if img_b is None:
        return fail(state, "第二帧取图失败")

    try:
        import numpy as np

        sa, sb = _small(img_a), _small(img_b)
        # 逐像素取三通道最大差：只在一个通道变化（如蓝色人移动）也能抓到
        d = np.abs(sa - sb).max(axis=2)
        mean_diff = float(d.mean())
        ratio = float((d > 25).mean())

        ha, hb = _hist(_gray(sa)), _hist(_gray(sb))
        corr = float(np.corrcoef(ha, hb)[0, 1]) if ha.size and hb.size else 1.0
    except Exception as e:
        return fail(state, f"差分计算失败: {type(e).__name__}: {e}")

    n_b, s_b = 0, 0.0
    try:
        n_b, s_b = sdk.detect_persons(img_b)
    except Exception:
        pass

    changed = bool(ratio >= thr or corr < 0.90)
    if not changed:
        verdict = "画面基本没变"
    elif n_a != n_b:
        verdict = f"人数从 {n_a} 变成 {n_b}，有人进出"
    else:
        verdict = f"画面有变化（{ratio*100:.1f}% 像素），可能有人移动或视角被遮挡"

    return ok(state,
              changed=changed,
              verdict=verdict,
              changed_ratio=round(ratio, 4),
              mean_diff=round(mean_diff, 2),
              hist_corr=round(corr, 3),
              persons_before=n_a, persons_after=n_b,
              score_before=round(s_a, 3), score_after=round(s_b, 3),
              wait_s=wait_s,
              note="本项目只做只读比对，未移动机器狗")
