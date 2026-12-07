"""机械狗侧客户端：采图 → 发给 S600 推理 → 拿结果做跟随/避障决策。

机械狗只做三件事：采集、传输、执行。重计算全在 S600 的 BPU 上。

用法：
    # 连板子推理
    python3 -m robot_vision_follow.client --host 10.20.40.36 --source usb

    # 用图片验证链路
    python3 -m robot_vision_follow.client --host 10.20.40.36 --source image --input /app/res/assets/kite.jpg

    # 不连板子，本地跑（板子上自己当客户端用）
    python3 -m robot_vision_follow.client --local --source synthetic
"""
from __future__ import annotations

import argparse
import json
import socket
import struct
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from . import protocol as P
from .avoidance import AvoidancePolicy, AvoidConfig, ObstacleField
from .follower import FollowConfig, FollowController


class InferClient:
    """S600 推理服务的客户端。"""

    def __init__(self, host: str, port: int = 9900, timeout: float = 10.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.sock: Optional[socket.socket] = None
        self._seq = 0
        self.latencies: List[float] = []

    def connect(self) -> None:
        self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        self.sock.settimeout(self.timeout)

    def close(self) -> None:
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

    def _call(self, kind: int, body: bytes) -> Tuple[int, bytes]:
        if self.sock is None:
            raise ConnectionError("未连接")
        self._seq += 1
        t0 = time.perf_counter()
        self.sock.sendall(P.encode(kind, self._seq, body))
        rk, _rseq, rbody = P.recv_msg(self.sock)
        self.latencies.append((time.perf_counter() - t0) * 1000)
        return rk, rbody

    # ------------------------------------------------------------------ 对外

    def ping(self) -> bool:
        try:
            rk, _ = self._call(P.KIND_PING, b"")
            return rk == P.KIND_PONG
        except Exception:
            return False

    def info(self) -> Dict[str, Any]:
        rk, body = self._call(P.KIND_INFO, b"")
        if rk != P.KIND_INFO_RESULT:
            raise RuntimeError(f"INFO 失败: {body[:200]!r}")
        return P.decode_json(body)

    def detect(self, img: np.ndarray, jpeg_quality: int = 85) -> Dict[str, Any]:
        """发一张 BGR 图，返回检测结果。"""
        import cv2

        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        if not ok:
            return {"ok": False, "error": "JPEG 编码失败"}
        rk, body = self._call(P.KIND_DETECT, enc.tobytes())
        if rk == P.KIND_ERROR:
            return {"ok": False, "error": P.decode_json(body).get("error", "未知错误")}
        return P.decode_json(body)

    def depth(self, depth_m: np.ndarray, fov_deg: float = 86.0, scale: float = 0.001) -> Dict[str, Any]:
        """发一张深度图，返回扇区障碍距离。

        depth_m: 米制深度图。内部转成 16 位原始值（毫米）再发，
        避免浮点传输的体积开销。
        """
        h, w = depth_m.shape[:2]
        raw = np.zeros((h, w), dtype=np.uint16)
        valid = np.isfinite(depth_m) & (depth_m > 0)
        raw[valid] = np.clip(depth_m[valid] * 1000.0, 0, 65534).astype(np.uint16)
        meta = json.dumps({"w": w, "h": h, "scale": scale, "fov": fov_deg}).encode("utf-8")
        meta = meta.ljust(64, b"\x00")[:64]
        rk, body = self._call(P.KIND_DEPTH, meta + raw.tobytes())
        if rk == P.KIND_ERROR:
            return {"ok": False, "error": P.decode_json(body).get("error", "未知错误")}
        return P.decode_json(body)


# ---------------------------------------------------------------- 本地推理（不联网）


class LocalInfer:
    """板子上自己当客户端用：直接调 BPU，不走网络。接口和 InferClient 一致。"""

    def __init__(self) -> None:
        from .detector import BpuDetector

        self.det = BpuDetector()
        self.latencies: List[float] = []

    def connect(self) -> None:
        pass

    def close(self) -> None:
        pass

    def ping(self) -> bool:
        return True

    def info(self) -> Dict[str, Any]:
        return {"service": "local", "model": self.det.fps_hint, "detector_ready": True}

    def detect(self, img: np.ndarray, jpeg_quality: int = 85) -> Dict[str, Any]:
        t0 = time.perf_counter()
        persons = self.det.detect_persons(img)
        h, w = img.shape[:2]
        lat = (time.perf_counter() - t0) * 1000
        self.latencies.append(lat)
        return {
            "ok": True,
            "size": [w, h],
            "persons": [{"score": round(p["score"], 3), "box": [round(v, 1) for v in p["box"]]} for p in persons],
            "latency_ms": round(lat, 2),
        }

    def depth(self, depth_m: np.ndarray, fov_deg: float = 86.0, scale: float = 0.001) -> Dict[str, Any]:
        t0 = time.perf_counter()
        obs = ObstacleField.from_depth(depth_m, fov_deg=fov_deg)
        lat = (time.perf_counter() - t0) * 1000
        self.latencies.append(lat)
        return {
            "ok": True,
            "sectors": obs.to_dict(),
            "min_distance": round(obs.min_distance(), 2) if np.isfinite(obs.min_distance()) else None,
            "latency_ms": round(lat, 2),
        }


# ---------------------------------------------------------------- 主流程


def main() -> int:
    ap = argparse.ArgumentParser(description="机械狗客户端")
    ap.add_argument("--host", default="10.20.40.36", help="S600 的 IP")
    ap.add_argument("--port", type=int, default=9900)
    ap.add_argument("--local", action="store_true", help="本地推理，不联网")
    ap.add_argument("--source", default="synthetic",
                    choices=["synthetic", "image", "video", "usb"])
    ap.add_argument("--input", default=None)
    ap.add_argument("--device", type=int, default=0)
    ap.add_argument("--frames", type=int, default=60)
    ap.add_argument("--target-dist", type=float, default=1.0)
    ap.add_argument("--jpeg-quality", type=int, default=85)
    ap.add_argument("--no-avoid", action="store_true")
    args = ap.parse_args()

    print("=" * 66)
    print("机械狗客户端（采集 → S600 推理 → 决策）")
    print("=" * 66)

    # ---- 推理通道 ----
    if args.local:
        client: Any = LocalInfer()
        client.connect()
        print(f"[infer] 本地 BPU: {client.info().get('model')}", flush=True)
    else:
        client = InferClient(args.host, args.port)
        try:
            client.connect()
        except Exception as e:
            print(f"[infer] 连不上 {args.host}:{args.port} — {e}", file=__import__("sys").stderr)
            print("        先在 S600 上启动: python3 -m robot_vision_follow.server --warmup", file=__import__("sys").stderr)
            return 2
        info = client.info()
        print(f"[infer] 已连 S600: {info.get('service')} / {info.get('model')}", flush=True)
        print(f"[infer] 检测器就绪: {info.get('detector_ready')}", flush=True)

    # ---- 数据源 ----
    from .main import ImageSource, SyntheticSource, UsbCamSource, VideoSource

    try:
        if args.source == "synthetic":
            src = SyntheticSource(frames=args.frames)
        elif args.source == "image":
            src = ImageSource(args.input or "/app/res/assets/kite.jpg")
        elif args.source == "video":
            src = VideoSource(args.input)
        else:
            src = UsbCamSource(args.device)
    except Exception as e:
        print(f"[source] 启动失败: {e}", file=__import__("sys").stderr)
        return 2
    print(f"[source] {args.source}", flush=True)

    follower = FollowController(FollowConfig(target_distance=args.target_dist))
    avoider = AvoidancePolicy(AvoidConfig())

    print("-" * 66, flush=True)
    n = 0
    t0 = time.perf_counter()
    try:
        while n < args.frames:
            img, depth = src.read()
            if img is None:
                break
            h, w = img.shape[:2]

            # ---- 推理：发到 S600 ----
            # 合成源是纯色方块，YOLO 认不出来，用内置模拟检测。
            # 真实图像/视频/相机才发到 S600 推理。
            if args.source == "synthetic":
                from .main import _fake_detect_from_depth

                persons = [
                    {"score": p["score"], "box": tuple(p["box"])}
                    for p in _fake_detect_from_depth(depth, w, h)
                ]
                lat_ms = 0.0
                ok = True
            else:
                res = client.detect(img, jpeg_quality=args.jpeg_quality)
                ok = res.get("ok", False)
                lat_ms = res.get("latency_ms", 0)
                persons = [
                    {"score": p["score"], "box": tuple(p["box"])}
                    for p in res.get("persons", [])
                ] if ok else []

            if not ok:
                print(f"[{n:3d}] 推理失败: {res.get('error')}", flush=True)
                n += 1
                continue

            # ---- 深度（避障也交给 S600）----
            sectors = None
            if depth is not None and not args.no_avoid:
                dres = client.depth(depth)
                if dres.get("ok"):
                    sectors = {
                        k: (v if v is not None else float("inf"))
                        for k, v in dres["sectors"].items()
                    }

            # ---- 跟随决策 ----
            depth_m = None
            if depth is not None and persons:
                x1, y1, x2, y2 = persons[0]["box"]
                cx, cy = int((x1 + x2) / 2), int((y1 + y2) / 2)
                if 0 <= cy < depth.shape[0] and 0 <= cx < depth.shape[1]:
                    v = float(depth[cy, cx])
                    depth_m = v if np.isfinite(v) and v > 0 else None

            follow = follower.update(persons, (w, h), depth_m=depth_m)

            # ---- 避障 ----
            if sectors:
                adv = avoider.decide(
                    ObstacleField(distances=sectors), follow.linear_x, follow.angular_z
                )
                out = adv.to_dict()
            else:
                out = follow.to_dict()

            if n % 10 == 0:
                p = persons[0] if persons else None
                pinfo = f"{p['score']:.2f}" if p else "无"
                print(
                    f"[{n:3d}] 人 {len(persons)} [{pinfo}]  推理 {lat_ms:.1f}ms  "
                    f"{follow.reason}  →  vx={out['linear_x']:+.2f} wz={out['angular_z']:+.2f}",
                    flush=True,
                )
            n += 1
    except KeyboardInterrupt:
        print("\n[client] 中断", flush=True)
    finally:
        src.close()
        client.close()

    elapsed = time.perf_counter() - t0
    print("-" * 66)
    print(f"处理 {n} 帧，耗时 {elapsed:.2f}s，整体 {n/max(elapsed,1e-6):.1f} fps", flush=True)
    if client.latencies:
        la = np.array(client.latencies)
        print(f"推理往返: 中位 {np.median(la):.1f}ms  p95 {np.percentile(la,95):.1f}ms  最大 {la.max():.1f}ms", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
