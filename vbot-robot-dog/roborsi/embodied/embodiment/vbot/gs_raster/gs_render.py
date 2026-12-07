"""调用 Mali OpenCL 光栅化器渲染高斯，返回 JPEG。

流程：numpy 高斯数组 → .bin + 相机矩阵 → /tmp/gs_raster → PPM → JPEG
"""
from __future__ import annotations

import io
import os
import subprocess
import tempfile
from typing import Optional, Tuple

import numpy as np

RASTER = os.environ.get("GS_RASTER", "/tmp/gs_raster")


def available() -> bool:
    return os.path.exists(RASTER)


def render(gaussians: np.ndarray, view: np.ndarray, width: int = 640,
           height: int = 360) -> Tuple[Optional[bytes], dict]:
    """渲染高斯。返回 (JPEG 字节, 统计)。"""
    stats = {"n": int(len(gaussians))}
    if not available():
        stats["error"] = f"{RASTER} 不存在（先编译 raster.c）"
        return None, stats
    if gaussians is None or len(gaussians) == 0:
        stats["error"] = "没有高斯"
        return None, stats
    try:
        from PIL import Image

        d = tempfile.mkdtemp(prefix="gs_")
        gb = os.path.join(d, "g.bin")
        vb = os.path.join(d, "v.txt")
        out = os.path.join(d, "o.ppm")
        np.ascontiguousarray(gaussians, dtype=np.float32).tofile(gb)
        with open(vb, "w") as fh:
            fh.write(" ".join(f"{float(v):.6f}" for v in np.asarray(view).reshape(-1)))
        r = subprocess.run([RASTER, gb, out, str(width), str(height),
                            str(len(gaussians)), vb],
                           capture_output=True, text=True, timeout=20)
        if r.returncode != 0 or not os.path.exists(out):
            stats["error"] = (r.stderr or r.stdout)[-200:]
            return None, stats
        # 解析耗时
        for line in r.stdout.splitlines():
            if "合计" in line:
                stats["line"] = line.strip()
        im = Image.open(out).convert("RGB")
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return buf.getvalue(), stats
    except Exception as e:
        stats["error"] = f"{type(e).__name__}: {e}"
        return None, stats
