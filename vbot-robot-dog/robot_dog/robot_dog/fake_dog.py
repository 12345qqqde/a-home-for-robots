#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fake_dog.py —— 模拟狗（本地回环），用来在没有真机/真机故障时验证
"建图 → 记忆 → 规划 → 动作" 整条链路。

世界：20m×14m 房间，四周墙；y=2 处一道隔断，x∈[2.0,3.2] 是门洞；
(5,-1) 附近有一张小桌子作为障碍。

接口与真机 dog_collector 对齐：
  GET  /api/state     位姿 + 900 点雷达 + bms + locomotion
  GET  /api/left.jpg  1×1 占位图
  POST /api/action    DagPresetRef(atom/move_param.json | atom/rotate_param.json)
  POST /api/stop      空 DagSpec
动作按真机实测比例生效：前进 0.57×、转向 1.0×，每个动作 1.5~2.5 秒。
"""
import argparse
import json
import math
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

WALLS = []
for t in np.arange(-10, 10, 0.1):
    WALLS.append((t, -7.0)); WALLS.append((t, 7.0))
for t in np.arange(-7, 7, 0.1):
    WALLS.append((-10.0, t)); WALLS.append((10.0, t))
for t in np.arange(-10, 10, 0.1):
    if not (2.0 <= t <= 3.2):
        WALLS.append((t, 2.0))
for i in range(8):
    for j in range(8):
        WALLS.append((5.0 + i * 0.1, -1.0 + j * 0.1))
WALLS = np.array(WALLS)

ROBOT = {"x": -6.0, "y": -4.0, "yaw": 0.0}
LOCK = threading.Lock()
FORWARD_SCALE = 0.57
TURN_SCALE = 1.0


def scan(n=360, max_range=8.0):
    with LOCK:
        x, y, yaw = ROBOT["x"], ROBOT["y"], ROBOT["yaw"]
    out = []
    c, s = math.cos(yaw), math.sin(yaw)
    for k in range(n):
        ang = -math.pi + 2 * math.pi * k / n
        dx, dy = math.cos(ang), math.sin(ang)
        wx, wy = c * dx - s * dy, s * dx + c * dy
        vx, vy = WALLS[:, 0] - x, WALLS[:, 1] - y
        proj = vx * wx + vy * wy
        perp = np.abs(vx * wy - vy * wx)
        hit = (perp < 0.06) & (proj > 0.05) & (proj < max_range)
        best = float(proj[hit].min()) if hit.any() else max_range
        if best < 0.12:
            best = 0.12
        out.append([round(dx * best, 3), round(dy * best, 3), 0.0, round(best, 3)])
    # 折成 900 点（与真机同量级）
    return out * 3


def apply_goal(goal):
    """解析 DagPresetRef 并推进模拟位姿。"""
    inp = goal.get("input") or {}
    rel = str(inp.get("relative_path") or "")
    args = {a.get("name"): a.get("value_json") for a in (inp.get("template_args") or [])}
    def val(k, default=0.0):
        v = args.get(k)
        if v is None:
            return default
        try:
            return float(v)
        except Exception:
            return default
    with LOCK:
        if "rotate" in rel:
            ang = val("angle_rad", 0.4) * TURN_SCALE
            ROBOT["yaw"] = math.atan2(math.sin(ROBOT["yaw"] + ang), math.cos(ROBOT["yaw"] + ang))
            secs = 1.7
            tool = "rotate"
        else:
            dist = val("distance_m", 0.3) * FORWARD_SCALE
            task = str(args.get("base_action_task") or "base_action.MOVE_FORWARD")
            dx = math.cos(ROBOT["yaw"]) * dist
            dy = math.sin(ROBOT["yaw"]) * dist
            if "MOVE_BACKWARD" in task:
                dx, dy = -dx, -dy
            elif "MOVE_LEFT" in task:
                dx, dy = -math.sin(ROBOT["yaw"]) * dist, math.cos(ROBOT["yaw"]) * dist
            elif "MOVE_RIGHT" in task:
                dx, dy = math.sin(ROBOT["yaw"]) * dist, -math.cos(ROBOT["yaw"]) * dist
            ROBOT["x"] += dx
            ROBOT["y"] += dy
            secs = 2.0
            tool = "move"
        # 简易碰撞：贴墙就停在墙内侧
        ROBOT["x"] = max(-9.85, min(9.85, ROBOT["x"]))
        ROBOT["y"] = max(-6.85, min(6.85, ROBOT["y"]))
        if abs(ROBOT["y"] - 2.0) < 0.12 and not (2.0 <= ROBOT["x"] <= 3.2):
            ROBOT["y"] = 2.12 if ROBOT["y"] > 2.0 else 1.88
    return tool, secs


def camera_jpeg():
    """合成一张第一人称画面：地板 + 墙 + 门洞 + 桌子，随位姿变化。

    门洞中心 (2.6, 2.0)，桌子 (5.4, -0.6)。让视觉链路（相机图 + 地图图）可端到端验证。
    """
    from PIL import Image, ImageDraw
    import io
    with LOCK:
        x, y, yaw = ROBOT["x"], ROBOT["y"], ROBOT["yaw"]
    W, H = 480, 300
    im = Image.new("RGB", (W, H), (58, 62, 70))
    d = ImageDraw.Draw(im)
    # 天花板 / 墙 / 地板
    d.rectangle([0, 0, W, 120], fill=(72, 76, 84))
    d.rectangle([0, 120, W, 175], fill=(96, 100, 108))
    d.polygon([(0, H), (W, H), (W, 175), (0, 175)], fill=(120, 116, 110))
    for i in range(1, 8):                      # 地板透视线
        yy = 175 + i * i * 2
        if yy < H:
            d.line([(0, yy), (W, yy)], fill=(104, 100, 95), width=1)

    def proj(wx, wy, w_m, h_m):
        dx, dy = wx - x, wy - y
        dist = math.hypot(dx, dy)
        if dist < 0.2:
            return None
        b = math.atan2(dy, dx) - yaw
        b = math.atan2(math.sin(b), math.cos(b))
        if abs(b) > 0.75:                      # 视场 ±43°
            return None
        cx = W / 2 - (b / 0.75) * (W / 2)
        w = max(6, w_m * 260 / dist)
        h = max(8, h_m * 260 / dist)
        base = 175 + min(110, 900 / dist)
        return (cx - w / 2, base - h, cx + w / 2, base), dist

    # 门洞（浅色门框 + 深色门内）
    p = proj(2.6, 2.0, 1.2, 2.05)
    if p:
        box, dist = p
        d.rectangle(box, fill=(228, 226, 220), outline=(150, 148, 142), width=3)
        inner = (box[0] + 6, box[1] + 6, box[2] - 6, box[3])
        d.rectangle(inner, fill=(38, 40, 46))
        d.text((box[0] + 4, max(2, box[1] - 12)), "EXIT", fill=(255, 240, 120))
    # 桌子（障碍）
    p = proj(5.4, -0.6, 0.9, 0.75)
    if p:
        box, _ = p
        d.rectangle(box, fill=(126, 92, 60), outline=(80, 58, 38), width=2)
    d.text((6, 6), f"sim cam  pose=({x:.2f},{y:.2f}) yaw={yaw:.2f}", fill=(210, 210, 210))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=72)
    return buf.getvalue()


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ct):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/state"):
            with LOCK:
                pose = {"x": round(ROBOT["x"], 4), "y": round(ROBOT["y"], 4),
                        "yaw": round(ROBOT["yaw"], 4), "z": 0.23,
                        "frame": "map", "publisher": "fake_slam"}
            st = {"pose": pose, "lidar": scan(), "detections": [],
                  "lidar_meta": {"raw": 900, "stride": 1},
                  "errors": {},
                  "locomotion": {"posture": "STANDING", "motion": "IDLE",
                                 "current_action": "RL_TROT", "source": "fake_fsm"},
                  "bms": {"soc": 86.0, "charge_state": "IDLE", "charging": False,
                          "voltage_mv": 42500},
                  "cam_meta": {"frame": "stereo_left", "publisher": "fake_stereo"},
                  "ts": time.time()}
            self._send(200, json.dumps(st, ensure_ascii=False).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/left.jpg") or self.path.startswith("/api/right.jpg"):
            self._send(200, camera_jpeg(), "image/jpeg")
            return
        self._send(404, b"{}", "application/json")

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(n).decode() or "{}")
        except Exception:
            body = {}
        if self.path.startswith("/api/action"):
            goal = body.get("goal") or {}
            tool, secs = apply_goal(goal)
            time.sleep(secs)
            with LOCK:
                p = {"x": round(ROBOT["x"], 3), "y": round(ROBOT["y"], 3),
                     "yaw": round(ROBOT["yaw"], 3)}
            self._send(200, json.dumps({"ok": True, "status": "SUCCEEDED",
                                        "tool": tool, "pose": p}).encode(),
                       "application/json")
            return
        self._send(200, json.dumps({"ok": True, "status": "STOPPED"}).encode(),
                   "application/json")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--x", type=float, default=-6.0)
    ap.add_argument("--y", type=float, default=-4.0)
    ap.add_argument("--yaw", type=float, default=0.0)
    a = ap.parse_args()
    ROBOT["x"], ROBOT["y"], ROBOT["yaw"] = a.x, a.y, a.yaw
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"[fake_dog] http://127.0.0.1:{a.port}  start pose ({a.x},{a.y},{a.yaw})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
