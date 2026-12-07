"""真机测试入口：Gemini 335 + core/ 全链路实测。

用法（在 robot_vision 包根目录下）：
  python -m robot_vision.realcam.run_test                  # 默认 40 帧
  python -m robot_vision.realcam.run_test --frames 60
  python -m robot_vision.realcam.run_test --known-size 50 50   # 方块真实边长 mm
  python -m robot_vision.realcam.run_test --no-temporal    # 关掉时域滤波做对比
  python -m robot_vision.realcam.run_test --save out/      # 存深度/彩色图
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any, Dict, Optional, Tuple

import numpy as np


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Orbbec Gemini 335 真机实测")
    p.add_argument("--frames", type=int, default=40, help="采集帧数")
    p.add_argument("--depth-size", type=int, nargs=2, default=[848, 480], metavar=("W", "H"))
    p.add_argument("--color-size", type=int, nargs=2, default=[1280, 720], metavar=("W", "H"))
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--no-align", action="store_true", help="关闭硬件 D2C 对齐")
    p.add_argument("--no-temporal", action="store_true", help="关闭时域滤波（对比用）")
    p.add_argument("--alpha", type=float, default=0.30, help="时域 IIR 权重")
    p.add_argument("--persistence", type=int, default=3, help="空洞保留帧数")
    p.add_argument("--ransac", type=float, default=0.004, help="平面拟合阈值 m")
    p.add_argument("--known-size", type=float, nargs=2, default=None, metavar=("L", "W"),
                   help="方块真实长宽 mm，用于尺寸比对")
    p.add_argument("--save", type=str, default=None, help="保存图像的目录")
    p.add_argument("--json", type=str, default=None, help="结果写 JSON 文件")
    p.add_argument("--quiet", action="store_true")
    return p.parse_args()


def main() -> int:
    args = _parse_args()

    try:
        from .orbbec_source import OrbbecSource
    except ImportError as e:
        print(f"导入采集器失败：{e}", file=sys.stderr)
        print("需要 pyorbbecsdk2：pip install pyorbbecsdk2", file=sys.stderr)
        return 2

    from .real_pipeline import run

    print("正在打开 Orbbec Gemini 335 ...", flush=True)
    try:
        src = OrbbecSource(
            depth_size=tuple(args.depth_size),
            color_size=tuple(args.color_size),
            fps=args.fps,
            align=not args.no_align,
        )
    except Exception as e:
        print(f"打开相机失败：{e}", file=sys.stderr)
        return 2

    print(f"  {src.info.name}  SN {src.info.serial}  固件 {src.info.firmware}  {src.info.connection}")
    print(f"  深度 {args.depth_size[0]}x{args.depth_size[1]}  彩色 {args.color_size[0]}x{args.color_size[1]}"
          f"  对齐 {'开' if not args.no_align else '关'}", flush=True)

    if not args.quiet:
        print("\n请把相机对准桌面，桌面上放 1–3 个方块（边长 30–60mm，高度 30–55mm），")
        print("距离桌面 0.3–0.7 m，保持相机静止。", flush=True)
        try:
            input("摆好后按回车开始采集 ... ")
        except (EOFError, KeyboardInterrupt):
            print()

    print(f"\n采集 {args.frames} 帧 ...", flush=True)
    t0 = time.perf_counter()
    frames = src.read_many(args.frames)
    elapsed = time.perf_counter() - t0
    print(f"  实际 {len(frames)} 帧，{elapsed:.2f}s，{len(frames)/max(elapsed,1e-6):.1f} fps", flush=True)

    if args.save:
        os.makedirs(args.save, exist_ok=True)
        try:
            import cv2

            f0 = frames[0]
            d = f0.depth
            valid = np.isfinite(d)
            if valid.any():
                lo, hi = np.percentile(d[valid], [1, 99])
                norm = np.clip((np.nan_to_num(d, nan=hi) - lo) / max(hi - lo, 1e-6), 0, 1)
                vis = cv2.applyColorMap((norm * 255).astype(np.uint8), cv2.COLORMAP_JET)
                vis[~valid] = 0
                cv2.imwrite(os.path.join(args.save, "depth_first.png"), vis)
            if f0.color is not None:
                cv2.imwrite(os.path.join(args.save, "color_first.png"), f0.color)
            np.save(os.path.join(args.save, "depth_first.npy"), f0.depth.astype(np.float32))
            print(f"  已保存到 {args.save}", flush=True)
        except Exception as e:
            print(f"  保存图像失败：{e}", file=sys.stderr)

    device_info: Dict[str, Any] = {
        "name": src.info.name,
        "vid": f"{src.info.vid:04X}",
        "pid": f"{src.info.pid:04X}",
        "serial": src.info.serial,
        "firmware": src.info.firmware,
        "connection": src.info.connection,
    }
    stream_info: Dict[str, Any] = {
        "depth": f"{args.depth_size[0]}x{args.depth_size[1]}@{args.fps}",
        "color": f"{args.color_size[0]}x{args.color_size[1]}@{args.fps}",
        "align": not args.no_align,
        "fps_measured": round(len(frames) / max(elapsed, 1e-6), 1),
    }
    src.close()

    report = run(
        frames,
        use_temporal=not args.no_temporal,
        temporal_alpha=args.alpha,
        temporal_persistence=args.persistence,
        ransac_threshold=args.ransac,
        known_size_mm=tuple(args.known_size) if args.known_size else None,
        device_info=device_info,
        stream_info=stream_info,
        verbose=not args.quiet,
    )

    if args.json:
        payload = {
            "device": report.device,
            "stream": report.stream,
            "frames": report.frames,
            "fusion": report.fusion,
            "tracks": [
                {
                    "track_id": t.track_id,
                    "n_frames": t.n_frames,
                    "centroid_mean_m": t.centroid_mean,
                    "centroid_std_mm": t.centroid_std_mm,
                    "centroid_spread_mm": t.centroid_spread_mm,
                    "yaw_std_deg": t.yaw_std_deg,
                    "size_mean_mm": t.size_mean_mm,
                    "size_std_mm": t.size_std_mm,
                    "inlier_mean": t.inlier_mean,
                    "visibility_mean": t.visibility_mean,
                    "depth_mean_m": t.depth_mean_m,
                }
                for t in report.tracks
            ],
            "grasp": report.grasp,
            "state_trace": report.state_trace,
            "timing_ms": report.timing_ms,
            "success": report.success,
            "notes": report.notes,
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        print(f"\n结果已写入 {args.json}")

    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
