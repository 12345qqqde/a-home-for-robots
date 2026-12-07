"""metis_sim.server —— 虚拟环境仿真服务（HTTP + JSON + PNG）

端点：
  GET  /                    查看器页面
  GET  /api/meta            场景列表
  GET  /api/scene?scene=    场景几何（墙/箱体/巡检点）
  GET  /api/state           实时状态（位姿/扫描进度/规划结果/栅格）
  GET  /api/fpv.png         狗的第一人称 RGB
  GET  /api/depth.png       深度图（灰度）
  GET  /api/lidar           激光 360 线
  POST /api/plan            用 QUBO 规划巡检路线（本机 SA；有 METIS_API_KEY 则同时提交云端 SA）
  POST /api/start           开始按规划路线自动扫描
  POST /api/stop            暂停
  POST /api/reset           重置场景
  GET  /api/dataset         已采集的训练样本统计
"""

import io
import json
import math
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import cv2
import numpy as np

from .planning import plan as make_plan
from .world import PRESETS, World, OccupancyGrid, KIND_COLORS

HERE = Path(__file__).resolve().parent
DATASET = HERE / "dataset"
DATASET.mkdir(exist_ok=True)

SPEED = 0.55          # m/s
TURN = 1.4            # rad/s
TICK = 0.1            # s
REACH = 0.35


class Sim:
    def __init__(self, scene="warehouse"):
        self.lock = threading.Lock()
        self.scene_name = scene
        self.world = World(scene)
        self.grid = OccupancyGrid(*self.world.size)
        x, y, yaw = self.world.start
        self.pose = [x, y, yaw]
        self.route = []          # [(x,y), ...] 含起点
        self.wp = 0
        self.exploring = False
        self.thread = None
        self.plan_info = None
        self.run_dir = None
        self.frames = 0
        self.max_frames = 150
        self.ticks = 0
        self.fps = 0.0
        self._last_t = time.time()
        self.rgb, self.depth, self.dist = self.world.render(*self.pose)
        self.lidar = self.world.lidar(*self.pose[:2])

    # ------------------------------------------------------------ 控制
    def reset(self, scene=None):
        if scene and scene != self.scene_name:
            self.scene_name = scene
            self.world = World(scene)
        self.grid = OccupancyGrid(*self.world.size)
        x, y, yaw = self.world.start
        with self.lock:
            self.pose = [x, y, yaw]
            self.route = []
            self.wp = 0
            self.exploring = False
            self.plan_info = None
            self.run_dir = None
            self.frames = 0
            self.ticks = 0
        self.refresh_view()

    def set_route(self, pts):
        with self.lock:
            self.route = [[float(p[0]), float(p[1])] for p in pts]
            self.wp = 0
            self.run_dir = None
            self.frames = 0

    def start(self):
        if not self.route:
            return False, "还没有规划路线（先 POST /api/plan）"
        self.run_dir = DATASET / f"{self.scene_name}_{time.strftime('%Y%m%d_%H%M%S')}"
        self.run_dir.mkdir(exist_ok=True)
        with self.lock:
            self.exploring = True
            self.wp = 1 if len(self.route) > 1 else 0
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
        return True, "开始扫描"

    def stop(self):
        with self.lock:
            self.exploring = False
        return True, "已暂停"

    def refresh_view(self):
        x, y, yaw = self.pose
        rgb, depth, dist = self.world.render(x, y, yaw)
        self.rgb, self.depth, self.dist = rgb, depth, dist

    # ------------------------------------------------------------ 主循环
    def _loop(self):
        while True:
            t0 = time.time()
            with self.lock:
                running = self.exploring
                route = list(self.route)
                wp = self.wp
                pose = list(self.pose)
            if not running:
                time.sleep(0.1)
                continue
            if wp >= len(route):
                with self.lock:
                    self.exploring = False
                continue
            tx, ty = route[wp]
            dx, dy = tx - pose[0], ty - pose[1]
            dist = math.hypot(dx, dy)
            if dist < REACH:
                with self.lock:
                    self.wp = min(self.wp + 1, len(route))
                continue
            err = math.atan2(dy, dx) - pose[2]
            err = (err + math.pi) % (2 * math.pi) - math.pi
            step = TURN * TICK
            pose[2] += max(-step, min(step, err))
            if abs(err) < 0.45:
                pose[0] += math.cos(pose[2]) * SPEED * TICK
                pose[1] += math.sin(pose[2]) * SPEED * TICK
            with self.lock:
                self.pose = pose
                self.ticks += 1
            self.refresh_view()
            if self.ticks % 3 == 0:
                lid = self.world.lidar(pose[0], pose[1])
                self.lidar = lid
                self.grid.update(pose[0], pose[1], lid)
            if self.run_dir is not None and self.ticks % 8 == 0 and self.frames < self.max_frames:
                self._save_sample()
            with self.lock:
                self.fps = round(0.95 * self.fps + 0.05 * (1.0 / max(time.time() - t0, 1e-3)), 2)
            time.sleep(max(0.0, TICK - (time.time() - t0)))

    def _write_png(self, path, arr):
        """Windows 下 cv2.imwrite 对中文路径会静默失败，改用 imencode + 字节写入。"""
        ok, buf = cv2.imencode(".png", arr)
        if ok:
            Path(path).write_bytes(buf.tobytes())

    def _save_sample(self):
        n = self.frames + 1
        self._write_png(self.run_dir / f"{n:04d}_rgb.png", self.rgb)
        self._write_png(self.run_dir / f"{n:04d}_depth.png", self.depth)
        rec = {
            "n": n, "t": round(time.time(), 3),
            "pose": [round(v, 3) for v in self.pose],
            "lidar": [round(float(v), 2) for v in self.lidar[::6]],
            "scene": self.scene_name,
        }
        with open(self.run_dir / "samples.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.frames = n

    # ------------------------------------------------------------ 状态
    def state(self):
        g = self.grid.stats()
        with self.lock:
            return {
                "scene": self.scene_name,
                "pose": [round(v, 3) for v in self.pose],
                "exploring": self.exploring,
                "wp": self.wp,
                "route_len": len(self.route),
                "ticks": self.ticks,
                "fps": self.fps,
                "grid": g,
                "plan": self.plan_info,
                "dataset": {"frames": self.frames, "dir": str(self.run_dir.name) if self.run_dir else None},
                "samples_total": sum(1 for _ in DATASET.glob("*/samples.jsonl")),
            }


SIM = Sim("warehouse")


def _png(arr):
    ok, buf = cv2.imencode(".png", arr)
    return buf.tobytes() if ok else b""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 安静
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode())

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode())
        except Exception:
            return {}

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        p = u.path
        if p in ("/", "/index.html"):
            html = (HERE / "index.html").read_bytes()
            return self._send(200, html, "text/html; charset=utf-8")
        if p == "/api/meta":
            return self._json({"scenes": list(PRESETS), "current": SIM.scene_name})
        if p == "/api/scene":
            w = SIM.world
            return self._json({
                "name": w.name, "size": w.size, "wall_h": w.wall_h, "start": w.start,
                "walls": [list(map(float, s)) for s in w.walls],
                "boxes": w.boxes,
                "kind_colors": KIND_COLORS,
                "pois": (SIM.plan_info or {}).get("points"),
            })
        if p == "/api/state":
            return self._json(SIM.state())
        if p == "/api/fpv.png":
            return self._send(200, _png(SIM.rgb), "image/png")
        if p == "/api/depth.png":
            return self._send(200, _png(SIM.depth), "image/png")
        if p == "/api/lidar":
            return self._json({"ranges": [round(float(v), 3) for v in SIM.lidar]})
        if p == "/api/dataset":
            runs = []
            for d in sorted(DATASET.glob("*")):
                if d.is_dir():
                    runs.append({"run": d.name, "frames": len(list(d.glob("*_rgb.png")))})
            return self._json({"runs": runs[-20:], "total_runs": len(runs)})
        return self._json({"error": "not found", "path": p}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        body = self._body()
        if u.path == "/api/plan":
            scene = body.get("scene") or SIM.scene_name
            k = int(body.get("k") or 8)
            if scene != SIM.scene_name:
                SIM.reset(scene)
            t0 = time.time()
            info = make_plan(SIM.world, k=k, use_cloud=bool(body.get("use_cloud", True)))
            info["ms"] = int((time.time() - t0) * 1000)
            SIM.plan_info = {k_: v for k_, v in info.items() if k_ != "history"}
            order = info["order"]
            pts = [info["points"][i] for i in order]
            SIM.set_route([SIM.world.start[:2]] + pts)
            return self._json({"ok": True, "plan": SIM.plan_info})
        if u.path == "/api/start":
            ok, msg = SIM.start()
            return self._json({"ok": ok, "msg": msg})
        if u.path == "/api/stop":
            ok, msg = SIM.stop()
            return self._json({"ok": ok, "msg": msg})
        if u.path == "/api/reset":
            SIM.reset(body.get("scene"))
            return self._json({"ok": True, "scene": SIM.scene_name})
        return self._json({"error": "not found", "path": u.path}, 404)


def main(port=8899):
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"[metis_sim] http://127.0.0.1:{port}/   场景: {list(PRESETS)}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
