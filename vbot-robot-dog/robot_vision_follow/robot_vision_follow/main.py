"""视觉跟随 + 避障主程序。

三个模块串起来：
    相机/视频 → BpuDetector（人体检测）→ FollowController（跟随）
                                          ↓
                        深度图/雷达 → AvoidancePolicy（避障）→ 速度指令

相机没接时用 `--source image|video|synthetic` 验证算法链路，
接上相机后换成 `--source usb` 或 `--source orbbec`。

用法：
  # 板子上，用图片验证检测 + 跟随
  python3 -m robot_vision_follow.main --source image --input /app/res/assets/kite.jpg

  # 用视频验证（逐帧）
  python3 -m robot_vision_follow.main --source video --input /path/to.mp4

  # 不需要相机，纯算法验证
  python3 -m robot_vision_follow.main --source synthetic

  # 接上 USB 相机后
  python3 -m robot_vision_follow.main --source usb --device 0

  # 接上 Gemini 335（深度 + 避障）
  python3 -m robot_vision_follow.main --source orbbec
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Dict, List, Optional, Tuple

import numpy as np

from .avoidance import AvoidancePolicy, AvoidConfig, ObstacleField
from .follower import FollowConfig, FollowController


# ---------------------------------------------------------------- 数据源


class Source:
    """数据源接口：给一帧 BGR 图，可选给一张深度图。"""

    def read(self) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        raise NotImplementedError

    def close(self) -> None:
        pass


class ImageSource(Source):
    """单张图片（验证检测用）。"""

    def __init__(self, path: str) -> None:
        import cv2

        self.img = cv2.imread(path)
        if self.img is None:
            raise RuntimeError(f"读不到图片: {path}")
        self._done = False

    def read(self):
        if self._done:
            return None, None
        self._done = True
        return self.img, None


class VideoSource(Source):
    """视频文件。"""

    def __init__(self, path: str, loop: bool = True) -> None:
        import cv2

        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise RuntimeError(f"打不开视频: {path}")
        self.loop = loop

    def read(self):
        ok, frame = self.cap.read()
        if not ok:
            if not self.loop:
                return None, None
            self.cap.set(0, 0)
            ok, frame = self.cap.read()
            if not ok:
                return None, None
        return frame, None

    def close(self) -> None:
        self.cap.release()


class UsbCamSource(Source):
    """USB 摄像头（接上后用）。"""

    def __init__(self, device: int = 0, width: int = 640, height: int = 480) -> None:
        import cv2

        self.cap = cv2.VideoCapture(device)
        if not self.cap.isOpened():
            raise RuntimeError(f"打不开摄像头 {device}")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    def read(self):
        ok, frame = self.cap.read()
        return (frame, None) if ok else (None, None)

    def close(self) -> None:
        self.cap.release()


class SyntheticSource(Source):
    """合成场景：一个「人」在画面里左右移动，前方有个障碍物。

    不需要任何硬件，用来验证跟随 + 避障的算法逻辑。
    """

    def __init__(self, w: int = 640, h: int = 480, frames: int = 400) -> None:
        self.w, self.h = w, h
        self.frames = frames
        self.i = 0

    def read(self):
        if self.i >= self.frames:
            return None, None
        import cv2

        t = self.i / 30.0
        img = np.full((self.h, self.w, 3), 60, dtype=np.uint8)

        # 人：左右正弦移动
        px = int(self.w / 2 + self.w * 0.30 * np.sin(t * 0.8))
        py = self.h // 2
        bw, bh = 70, 150
        cv2.rectangle(img, (px - bw // 2, py - bh // 2), (px + bw // 2, py + bh // 2), (200, 200, 200), -1)
        cv2.circle(img, (px, py - bh // 2 + 25), 18, (230, 230, 230), -1)

        # 深度图：人在 1.2m，背景 3m
        depth = np.full((self.h, self.w), 3.0, dtype=np.float32)
        depth[py - bh // 2:py + bh // 2, px - bw // 2:px + bw // 2] = 1.2
        # 每 3 秒前方出现一个 0.5m 的障碍
        if int(t / 3) % 2 == 1:
            ox = int(self.w * 0.55 + self.w * 0.1 * np.sin(t))
            depth[self.h // 3:2 * self.h // 3, ox - 60:ox + 60] = 0.5

        self.i += 1
        return img, depth


class OrbbecSource(Source):
    """Orbbec Gemini 335（深度 + 彩色）。

    需要 pyorbbecsdk2（arm64 版）。这是占位实现，板端装好 SDK 后完善。
    """

    def __init__(self, depth_size=(848, 480), color_size=(1280, 720)) -> None:
        from robot_touch.orbbec_source import OrbbecSource as _Ob  # 复用采集器

        self._src = _Ob(depth_size=depth_size, color_size=color_size, align=True)

    def read(self):
        f = self._src.read()
        if f is None:
            return None, None
        return f.color, f.depth

    def close(self) -> None:
        self._src.close()


# ---------------------------------------------------------------- 主流程


def main() -> int:
    ap = argparse.ArgumentParser(description="视觉跟随 + 避障")
    ap.add_argument("--source", default="synthetic",
                    choices=["synthetic", "image", "video", "usb", "orbbec"])
    ap.add_argument("--input", default=None, help="image/video 的路径")
    ap.add_argument("--device", type=int, default=0, help="USB 摄像头索引")
    ap.add_argument("--frames", type=int, default=120, help="跑多少帧后退出")
    ap.add_argument("--score", type=float, default=0.45, help="检测置信度门限")
    ap.add_argument("--target-dist", type=float, default=1.0, help="期望跟随距离（米）")
    ap.add_argument("--no-avoid", action="store_true", help="关闭避障")
    ap.add_argument("--save", default=None, help="把带标注的图存到这个目录")
    ap.add_argument("--json", default=None, help="把每帧结果写到这个文件")
    args = ap.parse_args()

    print("=" * 66)
    print("视觉跟随 + 避障")
    print("=" * 66)

    # ---- 数据源 ----
    try:
        if args.source == "synthetic":
            src: Source = SyntheticSource(frames=args.frames)
        elif args.source == "image":
            src = ImageSource(args.input or "/app/res/assets/kite.jpg")
        elif args.source == "video":
            src = VideoSource(args.input)
        elif args.source == "usb":
            src = UsbCamSource(args.device)
        else:
            src = OrbbecSource()
    except Exception as e:
        print(f"[source] 启动失败: {e}", file=sys.stderr)
        return 2
    print(f"[source] {args.source}", flush=True)

    # ---- 检测器 ----
    det = None
    try:
        from .detector import BpuDetector

        det = BpuDetector(score_thres=args.score)
        print(f"[detector] {det.fps_hint}", flush=True)
    except Exception as e:
        print(f"[detector] BPU 检测器不可用（{type(e).__name__}: {e}）", flush=True)
        if args.source != "synthetic":
            print("          非合成源需要 BPU 检测器，退出", file=sys.stderr)
            return 2
        print("          合成源改用内置模拟检测", flush=True)

    follower = FollowController(FollowConfig(target_distance=args.target_dist))
    avoider = AvoidancePolicy(AvoidConfig())

    if args.save:
        os.makedirs(args.save, exist_ok=True)

    records: List[Dict] = []
    n = 0
    t0 = time.perf_counter()
    fps_acc: List[float] = []

    print("-" * 66, flush=True)
    try:
        while n < args.frames:
            t1 = time.perf_counter()
            img, depth = src.read()
            if img is None:
                break
            h, w = img.shape[:2]

            # ---- 检测 ----
            # 合成源是纯色方块，YOLO 认不出来，强制用内置模拟检测。
            # 真实图像/视频/相机才走 BPU。
            if args.source == "synthetic" or det is None:
                persons = _fake_detect_from_depth(depth, w, h)
            else:
                persons = det.detect_persons(img)

            # ---- 跟随 ----
            depth_m = None
            if depth is not None and persons:
                x1, y1, x2, y2 = persons[0]["box"]
                cx, cy = int((x1 + x2) / 2), int((y1 + y2) / 2)
                if 0 <= cy < depth.shape[0] and 0 <= cx < depth.shape[1]:
                    depth_m = float(depth[cy, cx])
                    if not np.isfinite(depth_m) or depth_m <= 0:
                        depth_m = None

            follow_cmd = follower.update(persons, (w, h), depth_m=depth_m)

            # ---- 避障 ----
            if args.no_avoid:
                final = follow_cmd.to_dict()
                final["avoid"] = None
            else:
                if depth is not None:
                    obs = ObstacleField.from_depth(depth)
                else:
                    obs = ObstacleField.simulated()
                adv = avoider.decide(obs, follow_cmd.linear_x, follow_cmd.angular_z)
                final = adv.to_dict()
                final["avoid"] = obs.to_dict()

            final["frame"] = n
            final["n_persons"] = len(persons)
            final["follow"] = follow_cmd.to_dict()
            records.append(final)

            dt = time.perf_counter() - t1
            if dt > 0:
                fps_acc.append(1.0 / dt)

            # 每 15 帧打一行
            if n % 15 == 0:
                p = persons[0] if persons else None
                pinfo = f"{p['score']:.2f} @({(p['box'][0]+p['box'][2])/2:.0f},{(p['box'][1]+p['box'][3])/2:.0f})" if p else "无"
                print(
                    f"[{n:3d}] 人 {len(persons)} [{pinfo}]  "
                    f"跟随: {follow_cmd.reason}  →  "
                    f"vx={final['linear_x']:+.2f} wz={final['angular_z']:+.2f}",
                    flush=True,
                )

            if args.save and n % 10 == 0:
                try:
                    import cv2

                    vis = img.copy()
                    for p in persons:
                        x1, y1, x2, y2 = (int(v) for v in p["box"])
                        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        cv2.putText(vis, f"{p['score']:.2f}", (x1, y1 - 6),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                    cv2.putText(vis, f"vx={final['linear_x']:+.2f} wz={final['angular_z']:+.2f}",
                                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
                    cv2.imwrite(os.path.join(args.save, f"frame_{n:04d}.jpg"), vis)
                except Exception:
                    pass

            n += 1
    except KeyboardInterrupt:
        print("\n[main] 中断", flush=True)
    finally:
        src.close()

    elapsed = time.perf_counter() - t0
    print("-" * 66)
    print(f"处理 {n} 帧，耗时 {elapsed:.2f}s，平均 {n/max(elapsed,1e-6):.1f} fps", flush=True)
    if fps_acc:
        print(f"单帧最慢 {min(fps_acc):.1f} fps，最快 {max(fps_acc):.1f} fps", flush=True)

    if args.json and records:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False, indent=2)
        print(f"[main] {len(records)} 条记录写入 {args.json}", flush=True)

    return 0


def _fake_detect_from_depth(depth, w: int, h: int):
    """合成源用：从深度图里找 1.0~1.5m 的那块当「人」。"""
    if depth is None:
        return []
    m = np.isfinite(depth) & (depth > 1.0) & (depth < 1.5)
    if not m.any():
        return []
    ys, xs = np.nonzero(m)
    return [{
        "cls_id": 0, "cls": "person", "score": 0.9,
        "box": (float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())),
    }]


if __name__ == "__main__":
    raise SystemExit(main())
