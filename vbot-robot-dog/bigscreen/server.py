#!/usr/bin/env python3
"""Vbot 大监控大屏 —— 全部实时数据，无模拟无造假。

数据源（全部真机实测端点）：
  127.0.0.1:8766  dog_collector（SSH 隧道到机器狗，官方 aorta CLI）
                  /api/state  位姿/雷达/运动/BMS/感知
                  /api/left.jpg  /api/right.jpg  双目 JPEG
  127.0.0.1:8770  dog_patrol（巡逻大脑）
                  /api/patrol  巡逻状态/LLM 决策日志/轨迹

本进程额外计算（真实算力，不是贴图）：
  双目去畸变(cv2.undistort, 官方 rational_polynomial) → SGBM 立体匹配
  → 视差 → 深度(Z = fx*B/d, B=0.0695m 来自 /slam/static_transforms 实测)
  → 相机系点云 → 机体/世界系（用真位姿 yaw）→ 视觉占据栅格(累积+衰减)
  → 与雷达点云做最近邻对齐误差评估
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import threading
import time
import traceback
import urllib.request
import concurrent.futures as cf
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("BS_PORT", "8775"))
DOG = os.environ.get("DOG_URL", "http://127.0.0.1:8766")
PATROL = os.environ.get("PATROL_URL", "http://127.0.0.1:8770")
# 狗掉线后自动在局域网找回来（采集器绑 0.0.0.0:8766）。找到就切过去，不写死 IP。
LAN_PREFIXES = [p for p in os.environ.get(
    "BS_LAN_PREFIXES", "10.20.40,192.168.43,192.168.137,192.168.148,192.168.1,192.168.31"
).split(",") if p]
STALE_S = float(os.environ.get("BS_STALE_S", "6"))   # 超过它算断流
_discover_lock = threading.Lock()

# ---- 真机标定（/stereo_left/camera_info 原始 1920x1080）----
FX0, FY0, CX0, CY0 = 788.193359375, 788.234619140625, 957.283996582031, 538.738159179688
DIST = np.array([0.669363796711, 0.034548588097, -0.000091960901,
                 -0.000039125898, -0.001657722634, 1.045942544937,
                 0.180312380195, -0.003936416935], np.float64)
BASE_M = 0.0695          # TF: head_link->stereo_left y=+0.0349, ->stereo_right y=-0.0346
CAM_FWD, CAM_LEFT = 0.098, 0.035   # TF 平移（head_link 前向/左向）

SH = {"lock": threading.Lock(), "dog": {}, "patrol": {}, "vision": {},
      "depth_jpg": None, "left": None, "right": None, "traj": [],
      "err": {}, "err_t": {}, "t": {}}

_ts = lambda: time.strftime("%H:%M:%S")


def http_json(url: str, timeout: float = 5.0) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def http_bytes(url: str, timeout: float = 6.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def put(key, val, errkey=None):
    with SH["lock"]:
        SH[key] = val
        SH["t"][errkey or key] = time.time()
        if errkey and errkey in SH["err"]:
            SH["err"].pop(errkey, None)


def mark_err(key, msg):
    """只记录错误，不动 SH["t"][key] —— age 必须反映「最后一次成功」的时间。
    绝不刷新时间戳来伪装成实时。"""
    with SH["lock"]:
        SH["err"][key] = f"{_ts()} {msg}"[:300]
        SH["err_t"][key] = time.time()


class Vision:
    """真实双目环境建模：去畸变→SGBM→深度→世界系点云→占据栅格。"""

    def __init__(self):
        self.n_disp = 96   # 实测 96/bs5: 有效 68%、p50 0.77m，比 128 更快更准
        self.bs = 5
        self.sgbm = cv2.StereoSGBM_create(
            minDisparity=0, numDisparities=self.n_disp, blockSize=self.bs,
            P1=8 * self.bs * self.bs, P2=32 * self.bs * self.bs,
            disp12MaxDiff=1, uniquenessRatio=10, speckleWindowSize=100,
            speckleRange=2, mode=cv2.STEREO_SGBM_MODE_SGBM_3WAY)
        self.grid = {}          # (ix, iy) -> 命中计数
        self.res = 0.15
        self.max_pts = 6000     # 每帧参与建图/对齐的视觉点上限（内存安全）
        self.n_frames = 0
        self.fps = 0.0
        self.t_last = time.time()
        self.k = None

    def calib(self, w: int):
        s = w / 1920.0
        K = np.array([[FX0 * s, 0, CX0 * s], [0, FY0 * s, CY0 * s], [0, 0, 1]], np.float64)
        return K, FX0 * s

    def run(self):
        while True:
            t0 = time.time()
            try:
                # 只用 img_loop 缓存里「真实新鲜」的双目帧：过期就明确报断流，不拿旧帧充新。
                with SH["lock"]:
                    Lb, Rb = SH["left"], SH["right"]
                    tl, tr = SH["t"].get("left", 0), SH["t"].get("right", 0)
                now = time.time()
                if not Lb or not Rb:
                    raise RuntimeError("双目无数据（采集器未连上）")
                if now - min(tl, tr) > 8.0:   # 慢链路下单次取图可达数秒，8s 未更新才算真的断
                    raise RuntimeError(f"双目数据过期 {now - min(tl, tr):.1f}s")
                L = cv2.imdecode(np.frombuffer(Lb, np.uint8), cv2.IMREAD_GRAYSCALE)
                R = cv2.imdecode(np.frombuffer(Rb, np.uint8), cv2.IMREAD_GRAYSCALE)
                if L is None or R is None:
                    raise RuntimeError("JPEG 解码失败")
                if L.shape != R.shape:
                    raise RuntimeError(f"左右尺寸不一致 {L.shape} vs {R.shape}")
                H, W = L.shape
                K, fx = self.calib(W)
                self.k = K
                Lu = cv2.undistort(L, K, DIST)
                Ru = cv2.undistort(R, K, DIST)
                disp = self.sgbm.compute(Lu, Ru).astype(np.float32) / 16.0
                d = disp
                vmask = (d > 1.0) & (d < self.n_disp)
                z = np.zeros_like(d)
                z[vmask] = fx * BASE_M / d[vmask]
                zmask = vmask & (z > 0.15) & (z < 6.0)

                # 深度伪彩（真实视差→距离）
                viz = np.zeros((H, W), np.uint8)
                vv = (np.clip((z - 0.3) / 4.7, 0, 1) * 255).astype(np.uint8)
                viz[zmask] = 255 - vv[zmask]
                color = cv2.applyColorMap(viz, cv2.COLORMAP_TURBO)
                color[~zmask] = (18, 18, 18)
                ok, jpg = cv2.imencode(".jpg", color, [cv2.IMWRITE_JPEG_QUALITY, 82])
                if ok:
                    with SH["lock"]:
                        SH["depth_jpg"] = jpg.tobytes()

                # 点云（自适应步长 + 硬上限，防止内存爆炸——480x270 满帧能到 6 万点）
                stride = 3
                vs, us = np.where(zmask)   # np.where 返回 (行, 列)，这里 us=列 vs=行
                keep = (us % stride == 0) & (vs % stride == 0)
                us, vs = us[keep], vs[keep]
                if len(us) > self.max_pts:
                    sel = np.arange(0, len(us), max(1, len(us) // self.max_pts))[: self.max_pts]
                    us, vs = us[sel], vs[sel]
                zz = z[vs, us]
                if len(us):
                    X = (us.astype(np.float32) - CX0 * (W / 1920.0)) * zz / fx
                    Y = (vs.astype(np.float32) - CY0 * (W / 1920.0)) * zz / fx
                else:
                    X = Y = zz = np.zeros(0, np.float32)

                dog = SH.get("dog") or {}
                pose = dog.get("pose") or {}
                # 只有真有 xy 才算有全局位姿；否则点云只能留在机体/相机系，绝不假装是地图系
                has_pose = (pose.get("x") is not None) and (pose.get("y") is not None)
                yaw = float(pose.get("yaw", 0.0)) if has_pose else 0.0
                px = float(pose.get("x", 0.0)) if has_pose else 0.0
                py = float(pose.get("y", 0.0)) if has_pose else 0.0

                # 相机系 → 机体（x前 y左 z上）→ 世界（只转 yaw）
                fwd = zz + CAM_FWD
                left = -X + CAM_LEFT
                up = -Y
                cy_, sy_ = math.cos(yaw), math.sin(yaw)
                wx = px + cy_ * fwd - sy_ * left
                wy = py + sy_ * fwd + cy_ * left
                pts = np.stack([wx, wy, up], 1).astype(np.float32) if len(zz) else np.zeros((0, 3), np.float32)

                # 视觉占据栅格（仅在全球位姿可用时累积；没有位姿就明确不建图）
                if has_pose:
                    for (a, b) in zip(wx[::2], wy[::2]):
                        key = (int(math.floor(a / self.res)), int(math.floor(b / self.res)))
                        self.grid[key] = self.grid.get(key, 0.0) + 1.0
                    if self.n_frames % 3 == 0:
                        for k in list(self.grid.keys()):
                            self.grid[k] *= 0.92
                            if self.grid[k] < 0.2:
                                self.grid.pop(k, None)
                self.n_frames += 1

                # 与雷达的最近邻对齐误差（xy, 机体/世界同一系）
                lidar = dog.get("lidar") or []
                dd = float("nan")
                if lidar and len(pts) > 20:
                    lp = np.array([p[:3] for p in lidar[:600]], np.float32)
                    # 雷达点在机体系(x前 y左 z上) → 世界系（与视觉同一 yaw 变换）
                    lwx = px + cy_ * lp[:, 0] - sy_ * lp[:, 1]
                    lwy = py + sy_ * lp[:, 0] + cy_ * lp[:, 1]
                    wp = np.stack([lwx, lwy], 1).astype(np.float32)
                    vp = pts[::3, :2][:2000]          # 上限 2000 点，纯 float32 分块算最近邻
                    best = np.full(len(vp), 1e9, np.float32)
                    for i in range(0, len(wp), 100):
                        seg = wp[i:i + 100]
                        if len(seg) == 0:
                            continue
                        dx = vp[:, None, 0] - seg[None, :, 0]
                        dy = vp[:, None, 1] - seg[None, :, 1]
                        d2 = dx * dx + dy * dy
                        best = np.minimum(best, d2.min(1))
                    dd = float(np.median(np.sqrt(best)))

                # 占据栅格下发（以狗为中心 12m 窗口）
                ix0 = int(math.floor(px / self.res)) - 40
                iy0 = int(math.floor(py / self.res)) - 40
                cells = []
                for (a, b), c in self.grid.items():
                    i, j = a - ix0, b - iy0
                    if 0 <= i < 80 and 0 <= j < 80:
                        cells.append([i, j, round(min(c, 9.0), 1)])
                cells.sort(key=lambda c: -c[2])
                cells = cells[:2600]

                now = time.time()
                self.fps = 0.9 * self.fps + 0.1 / max(now - self.t_last, 1e-3)
                self.t_last = now
                vstat = {
                    "valid_pct": round(float(zmask.mean() * 100), 1),
                    "depth_p50": round(float(np.median(z[zmask])) if zmask.any() else 0, 2),
                    "depth_p90": round(float(np.percentile(z[zmask], 90)) if zmask.any() else 0, 2),
                    "points": int(len(pts)),
                    "grid_cells": int(len(self.grid)),
                    "align_err_m": None if math.isnan(dd) else round(dd, 2),
                    "fps": round(self.fps, 1),
                    "pose": has_pose,
                    "frame": "world" if has_pose else "body",
                    "w": W, "h": H,
                    "ts": now,
                    "fx": round(fx, 1), "baseline_m": BASE_M,
                    "cells": cells, "ix0": ix0, "iy0": iy0,
                    "pts3d": pts[::25].round(2).tolist(),
                }
                put("vision", vstat, "vision")
                # 轨迹
                if has_pose:
                    with SH["lock"]:
                        tr = SH["traj"]
                        if not tr or abs(tr[-1][0] - px) + abs(tr[-1][1] - py) > 0.02:
                            tr.append((px, py, yaw, now))
                            if len(tr) > 400:
                                tr.pop(0)
            except Exception as e:
                tb = traceback.format_exc()
                # 断流是正常状态，不刷 traceback；真异常才落 stderr
                if not isinstance(e, RuntimeError):
                    sys.stderr.write(tb)
                    sys.stderr.flush()
                mark_err("vision", f"{type(e).__name__}: {e}" if isinstance(e, RuntimeError)
                         else tb.splitlines()[-1])
                if isinstance(e, MemoryError):
                    import gc
                    gc.collect()          # 内存吃紧：回收后放慢，不让线程把自己拖死
                    time.sleep(3.0)
                else:
                    time.sleep(1.0)
            time.sleep(0.35)


def merge_loop():
    """汇总狗采集器 + 巡逻大脑状态。"""
    while True:
        try:
            d = http_json(f"{DOG}/api/state", 6)
            d.pop("left", None)
            d.pop("right", None)
            with SH["lock"]:
                SH["dog"] = d
                SH["t"]["dog"] = time.time()
                SH["err"].pop("dog", None)      # 拿到就清错误，不留陈旧提示
        except Exception:
            mark_err("dog", "采集器 8766 无响应")
        try:
            p = http_json(f"{PATROL}/api/patrol", 6)
            if isinstance(p.get("log"), list):
                p["log"] = p["log"][-90:]
            with SH["lock"]:
                SH["patrol"] = p
                SH["t"]["patrol"] = time.time()
                SH["err"].pop("patrol", None)
        except Exception:
            mark_err("patrol", "巡逻服务 8770 无响应")
        time.sleep(0.8)


def img_loop():
    """左右目并发取图，但每轮必须等两路都结束才进下一轮。

    旧实现每次循环都 submit、从不等待全部结束 -> 一次慢请求之后线程池队列
    无限积压，之后每张图都排在几百个废弃请求后面，前端从此永久断流。
    现在在途请求硬限制为「一轮 2 个」，慢就慢，不积压。

    图像源：优先 IMG_URL（本地 h265 接收器 stereo_receiver.py，30fps、
    不经 SSH 隧道）；没配或取不到时回落到狗的采集器 DOG。
    """
    ex = cf.ThreadPoolExecutor(max_workers=2)
    img_base = os.environ.get("IMG_URL", "").rstrip("/")

    def fetch(ep):
        if img_base:
            try:
                return http_bytes(f"{img_base}/api/{ep}.jpg", timeout=4)
            except Exception:
                pass          # 接收器没帧就走回落，别把大屏饿死
        return http_bytes(f"{DOG}/api/{ep}.jpg", timeout=20)   # 慢链路给足 20s

    while True:
        futs = {"left": ex.submit(fetch, "left"), "right": ex.submit(fetch, "right")}
        done, pending = cf.wait(list(futs.values()), timeout=25)
        for key, fu in futs.items():
            if fu in done:
                try:
                    b = fu.result()
                    if b:
                        with SH["lock"]:
                            SH[key] = b
                            SH["t"][key] = time.time()
                except Exception:
                    mark_err("img", f"双目图获取失败({key})")
            else:
                fu.cancel()
        with SH["lock"]:
            tl, tr = SH["t"].get("left"), SH["t"].get("right")
        if tl and tr and time.time() - min(tl, tr) < 10:
            with SH["lock"]:
                SH["err"].pop("img", None)
        # 本地接收器毫秒级就回，sleep(0.5) 会把它压到 2fps —— 那时只让出 20ms。
        time.sleep(0.02 if img_base else 0.5)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as fh:
                return self._send(200, fh.read(), "text/html; charset=utf-8")
        if p == "/api/state":
            now = time.time()
            with SH["lock"]:
                ages = {k: round(now - v, 2) for k, v in SH["t"].items()}
                out = {
                    "now": now,
                    "dog": SH["dog"],
                    "patrol": SH["patrol"],
                    "vision": SH["vision"],
                    "traj": SH["traj"][-300:],
                    "err": dict(SH["err"]),
                    "age": ages,
                    # 断流判定：超过 STALE_S 没拿到新数据就是断，必须让前端看得见
                    "stale": {k: (v > STALE_S) for k, v in ages.items()},
                    "last_ok": {k: time.strftime("%H:%M:%S", time.localtime(now - v))
                                for k, v in ages.items()},
                }
            return self._send(200, json.dumps(out, ensure_ascii=False).encode())
        for name, key, ctype in (("/api/left.jpg", "left", "image/jpeg"),
                                 ("/api/right.jpg", "right", "image/jpeg"),
                                 ("/api/depth.jpg", "depth_jpg", "image/jpeg")):
            if p == name:
                with SH["lock"]:
                    b = SH[key]
                if not b:
                    return self._send(204, b"", ctype)
                return self._send(200, b, ctype)
        if p == "/health":
            return self._send(200, b'{"ok":true}')
        self._send(404, b"{}")


def _probe_dog(ip: str):
    """该 IP 的 /api/state 是否是能用的狗采集器。"""
    try:
        with urllib.request.urlopen(f"http://{ip}:8766/api/state", timeout=0.8) as r:
            d = json.loads(r.read())
        if isinstance(d.get("pose"), dict):
            return f"http://{ip}:8766"
    except Exception:
        return None
    return None


def discovery_loop():
    """狗断流时扫局域网；隧道模式下只可能是链路问题，扫了没用还会制造风暴。"""
    global DOG
    import urllib.parse as _up
    last = 0.0
    while True:
        age = time.time() - SH["t"].get("dog", 0)
        via_tunnel = _up.urlparse(DOG).hostname in ("127.0.0.1", "localhost")
        if (not via_tunnel) and age > 20 and time.time() - last > 120:
            last = time.time()
            ips = [f"{pre}.{i}" for pre in LAN_PREFIXES for i in range(2, 255)]
            found = None
            with cf.ThreadPoolExecutor(40) as ex:
                for res in ex.map(_probe_dog, ips):
                    if res:
                        found = res
                        break
            if found:
                with _discover_lock:
                    if found != DOG:
                        print(f"[bigscreen] 发现机器狗采集器 {found}（自动切换）", flush=True)
                        DOG = found
        time.sleep(15)

def main():
    for fn in (merge_loop, img_loop, discovery_loop):
        threading.Thread(target=fn, daemon=True).start()
    threading.Thread(target=Vision().run, daemon=True).start()
    print(f"[bigscreen] http://127.0.0.1:{PORT}/  dog={DOG} patrol={PATROL}  (0.0.0.0)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()


