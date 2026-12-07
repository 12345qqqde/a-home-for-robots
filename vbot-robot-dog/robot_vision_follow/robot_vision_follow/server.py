"""S600 推理服务端：接收机械狗的图像，跑 BPU 检测，返回结果。

机械狗只负责采集和执行，重计算全在这边。

启动：
    python3 -m robot_vision_follow.server --port 9900

机械狗侧：
    python3 -m robot_vision_follow.client --host 10.20.40.36 --port 9900 --source usb
"""
from __future__ import annotations

import argparse
import json
import socket
import socketserver
import threading
import time
import traceback
from typing import Any, Dict, List, Optional

import numpy as np

from . import protocol as P


class InferState:
    """全局推理状态：检测器懒加载，避免每个连接都重新加载模型。"""

    lock = threading.Lock()
    detector = None
    detector_error: Optional[str] = None
    stats: Dict[str, Any] = {
        "requests": 0,
        "detect": 0,
        "depth": 0,
        "errors": 0,
        "started": time.time(),
    }

    @classmethod
    def get_detector(cls):
        if cls.detector is None and cls.detector_error is None:
            with cls.lock:
                if cls.detector is None and cls.detector_error is None:
                    try:
                        from .detector import BpuDetector

                        cls.detector = BpuDetector()
                    except Exception as e:
                        cls.detector_error = f"{type(e).__name__}: {e}"
        return cls.detector


class Handler(socketserver.BaseRequestHandler):
    """处理一个机械狗连接。"""

    def handle(self) -> None:
        peer = self.client_address
        print(f"[server] 连接来自 {peer[0]}:{peer[1]}", flush=True)
        try:
            while True:
                kind, seq, body = P.recv_msg(self.request)
                InferState.stats["requests"] += 1

                if kind == P.KIND_PING:
                    self.request.sendall(P.encode(P.KIND_PONG, seq, b""))

                elif kind == P.KIND_INFO:
                    self.request.sendall(P.encode_json(P.KIND_INFO_RESULT, seq, self._info()))

                elif kind == P.KIND_DETECT:
                    self.request.sendall(
                        P.encode_json(P.KIND_DETECT_RESULT, seq, self._detect(body))
                    )

                elif kind == P.KIND_DEPTH:
                    self.request.sendall(
                        P.encode_json(P.KIND_DEPTH_RESULT, seq, self._depth(body))
                    )

                else:
                    self.request.sendall(
                        P.encode_json(P.KIND_ERROR, seq, {"error": f"未知报文类型 {kind}"})
                    )
        except (ConnectionError, P.ProtocolError) as e:
            print(f"[server] {peer[0]} 断开: {e}", flush=True)
        except Exception:
            InferState.stats["errors"] += 1
            print(f"[server] 处理异常:\n{traceback.format_exc()}", flush=True)
        finally:
            print(f"[server] {peer[0]}:{peer[1]} 连接结束", flush=True)

    # ------------------------------------------------------------------ 处理

    def _info(self) -> Dict[str, Any]:
        det = InferState.get_detector()
        up = time.time() - InferState.stats["started"]
        return {
            "service": "rdk-s600-infer",
            "board": "RDK S600",
            "detector_ready": det is not None,
            "detector_error": InferState.detector_error,
            "model": det.fps_hint if det else None,
            "uptime_s": round(up, 1),
            "stats": dict(InferState.stats),
            "capabilities": ["detect", "depth"],
        }

    def _detect(self, body: bytes) -> Dict[str, Any]:
        """JPEG → 人体检测。"""
        t0 = time.perf_counter()
        InferState.stats["detect"] += 1

        det = InferState.get_detector()
        if det is None:
            return {"ok": False, "error": f"检测器不可用: {InferState.detector_error}"}

        try:
            import cv2

            arr = np.frombuffer(body, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None:
                return {"ok": False, "error": "JPEG 解码失败"}
        except Exception as e:
            return {"ok": False, "error": f"解码异常: {e}"}

        try:
            persons = det.detect_persons(img)
        except Exception as e:
            InferState.stats["errors"] += 1
            return {"ok": False, "error": f"检测异常: {e}"}

        h, w = img.shape[:2]
        return {
            "ok": True,
            "size": [w, h],
            "persons": [
                {
                    "score": round(p["score"], 3),
                    "box": [round(v, 1) for v in p["box"]],
                }
                for p in persons
            ],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    def _depth(self, body: bytes) -> Dict[str, Any]:
        """16 位深度图 → 5 扇区障碍距离。"""
        t0 = time.perf_counter()
        InferState.stats["depth"] += 1

        try:
            meta = json.loads(body[:64].decode("utf-8").split("\x00")[0])
            w, h = int(meta["w"]), int(meta["h"])
            scale = float(meta.get("scale", 0.001))
            raw = np.frombuffer(body[64:], dtype=np.uint16)
            if raw.size != w * h:
                return {"ok": False, "error": f"深度数据尺寸不符: {raw.size} != {w}*{h}"}
            depth = raw.reshape(h, w).astype(np.float32) * scale
            depth[(raw == 0) | (raw == 65535)] = np.nan
        except Exception as e:
            return {"ok": False, "error": f"深度解析失败: {e}"}

        try:
            from .avoidance import ObstacleField

            obs = ObstacleField.from_depth(depth, fov_deg=float(meta.get("fov", 86.0)))
        except Exception as e:
            InferState.stats["errors"] += 1
            return {"ok": False, "error": f"避障分析失败: {e}"}

        return {
            "ok": True,
            "sectors": obs.to_dict(),
            "min_distance": round(obs.min_distance(), 2) if np.isfinite(obs.min_distance()) else None,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }


class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    ap = argparse.ArgumentParser(description="S600 推理服务")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9900)
    ap.add_argument("--warmup", action="store_true", help="启动时预加载检测器")
    args = ap.parse_args()

    if args.warmup:
        print("[server] 预加载检测器 ...", flush=True)
        det = InferState.get_detector()
        print(f"[server] 检测器: {'就绪' if det else InferState.detector_error}", flush=True)

    srv = ThreadedServer((args.host, args.port), Handler)
    print("=" * 60)
    print(f"S600 推理服务 listening on {args.host}:{args.port}")
    print("  KIND_DETECT  图像 → 人体检测")
    print("  KIND_DEPTH   深度图 → 5 扇区障碍距离")
    print("  KIND_INFO    服务状态")
    print("=" * 60, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] 停止", flush=True)
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
