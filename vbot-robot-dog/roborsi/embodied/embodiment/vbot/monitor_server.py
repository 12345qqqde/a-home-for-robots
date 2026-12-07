"""实时监控平台后端：仿真 + 激光雷达建图 + 路径规划 + GPT-6.1-sol 决策，全部实时推送。

架构（S600 上运行）：
    线程 A  任务循环：LLM 决策 → 工具执行（navigate_to 内部实时回调）→ 结果回灌
    线程 B  HTTP 服务（stdlib），前端轮询 /api/state 取快照

接口：
    GET  /                 监控面板（HTML）
    GET  /api/state        JSON 快照：栅格地图 / 雷达射线 / 规划路径 / 轨迹 /
                           位姿 / 5 扇区 / 指标 / 阶段 / LLM 决策日志
    GET  /api/frame.jpg    最新 3D 渲染帧
    POST /api/mission      下发任务 {"goal":[x,y], "instruction":"..."}

LLM：
    默认用 GPT-6.1-sol（OpenDev）。连不上时自动降级到离线确定性引擎，
    并在 /api/state 的 llm_status 里如实标注，前端会显示出来。

启动：
    python3 -m roborsi.embodied.embodiment.vbot.monitor_server --port 8765
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("MUJOCO_GL", "egl")

import numpy as np  # noqa: E402
import mujoco  # noqa: E402

from roborsi.embodied.embodiment.vbot.agent import SKILLS, OpenDevLLM  # noqa: E402
from roborsi.embodied.embodiment.vbot.mj_sdk import MjVbotSDK  # noqa: E402
from roborsi.embodied.embodiment.vbot.gaussian_map import GaussianVoxelMap  # noqa: E402
from roborsi.embodied.embodiment.vbot.gs_raster import gs_builder, gs_render  # noqa: E402
from roborsi.embodied.embodiment.vbot.memory import SpatialMemory  # noqa: E402
from roborsi.embodied.embodiment.vbot.stereo_depth import stereo_pipeline  # noqa: E402
from roborsi.embodied.embodiment.vbot.nav import Navigator, OccupancyGrid  # noqa: E402
from roborsi.embodied.embodiment.vbot.world_builder import SCENARIOS, write_world  # noqa: E402

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(HERE_DIR, "monitor.html")

# ==================== 共享状态 ====================
class Shared:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state: Dict[str, Any] = {
            "phase": "idle", "t": 0.0, "llm_status": "unknown",
            "llm_model": "", "goal": None, "start": None,
            "pose": {"x": 0, "y": 0, "yaw": 0},
            "sectors": {}, "rays": [], "plan": [], "traj": [],
            "grid": None, "grid_meta": {},
            "metrics": {}, "llm_log": [], "obstacles": [], "person": None,
            "room": {"w": 6, "h": 6}, "error": None, "estop": False,
        }
        self.frame: Optional[bytes] = None
        self.mission: Optional[Dict[str, Any]] = None
        self.running = False

    def put(self, **kw) -> None:
        with self.lock:
            self.state.update(kw)

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return json.loads(json.dumps(self.state, default=str))

    def log_llm(self, entry: Dict[str, Any]) -> None:
        with self.lock:
            self.state["llm_log"].append(entry)
            if len(self.state["llm_log"]) > 60:
                self.state["llm_log"] = self.state["llm_log"][-60:]


SH = Shared()


# ==================== 任务循环 ====================
class Mission:
    def __init__(self, scenario: str, motion_mode: str, use_llm: bool,
                 model: str, endpoint: str, step_delay: float,
                 render: bool = True) -> None:
        self.scenario = scenario
        self.motion_mode = motion_mode
        self.use_llm = use_llm
        self.step_delay = step_delay
        self.render = render

        path, spec = write_world(scenario, "/tmp/monitor")
        self.spec = spec
        self.sdk = MjVbotSDK(world=path, start=spec.start, motion_mode=motion_mode)
        half = max(spec.w, spec.h) / 2 + 0.2
        self.nav = Navigator(self.sdk, grid=OccupancyGrid(-half, -half, half, half, 0.08),
                             on_step=self._on_step, step_delay=step_delay)
        self.llm = OpenDevLLM(model=model, base=endpoint) if use_llm else None
        # 长期记忆（SQLite 持久化，跨会话）：路径记忆 + 雷达快照 + 命名航点
        os.makedirs("/tmp/monitor", exist_ok=True)
        self.memory = SpatialMemory(path="/tmp/monitor/memory.db",
                                    session=f"mon_{int(time.time())}")
        self.waypoints: Dict[str, Any] = {}
        self._cloud_every = 4
        self._gauss_every = 8
        # 高斯占据概率体（激光雷达命中点 → 核密度）
        half = max(spec.w, spec.h) / 2 + 0.2
        self.gmap = GaussianVoxelMap(-half, -half, half, half, res=0.12,
                                     sigma_range=0.02, ang_res_deg=1.5)
        self._stereo_imgs = (None, None)
        # 增量高斯地图（边走边建）：双目深度 + 激光雷达点 → 高斯 → Mali OpenCL 渲染
        self.gs_chunks = []          # 累积的高斯块
        self.gs_max = 60000
        self._gs_every = 12
        self.renderer = None
        if render:
            try:
                self.renderer = mujoco.Renderer(self.sdk.model, 270, 480)
            except Exception as e:
                print(f"[monitor] 渲染不可用: {e}", flush=True)
                self.renderer = None
        self.t0 = time.time()
        self.frame_every = 3
        self._tick = 0

    # ---------- 实时推送 ----------
    def _on_step(self, nav: Navigator, pose: Dict) -> None:
        self._tick += 1
        g = nav.grid
        rays = nav.last_rays
        plan = nav.plans[-1] if nav.plans else []
        # 点云（16 线）——每几步推一次，太频繁会拖慢
        cloud = None
        if self._tick % self._cloud_every == 0:
            try:
                cloud = self.sdk.point_cloud(layers=16, rays=240, max_points=1200)
            except Exception:
                cloud = None
        # 长期记忆：每步记一个路点（位姿 + 雷达快照）
        try:
            self.memory.record(pose, nav.last_rays and
                               {k: v for k, v in zip(
                                   ("far_left", "left", "center", "right", "far_right"),
                                   [r["d"] for r in nav.last_rays[:5]])} or None,
                               action="nav")
        except Exception:
            pass
        SH.put(
            phase="moving",
            t=round(time.time() - self.t0, 2),
            pose={"x": round(pose["x"], 3), "y": round(pose["y"], 3),
                  "yaw": round(pose["yaw"], 3)},
            rays=rays,
            plan=[[round(x, 3), round(y, 3)] for x, y in plan],
            traj=[[round(x, 3), round(y, 3)] for x, y in nav.trajectory[-400:]],
            grid=g.data.tolist(),
            grid_meta={"nx": g.nx, "ny": g.ny, "res": g.res,
                       "x_min": g.x_min, "y_min": g.y_min},
            sectors=self.sdk._lidar_sectors(),
            metrics=self._metrics(pose),
            memory=self._memory_view(),
        )
        if cloud is not None:
            SH.put(cloud=cloud)
            # 激光雷达 → 高斯占据概率体（每个命中点一个高斯核）
            if self._tick % self._gauss_every == 0:
                try:
                    p0 = pose
                    for pt in cloud[:420]:
                        d = pt[3]
                        self.gmap.add_hit(p0["x"], p0["y"], 0.42,
                                          pt[0], pt[1], pt[2], d)
                    td = self.gmap.topdown(0.0, 0.6)
                    SH.put(gauss=[[round(float(v), 2) for v in row] for row in td],
                           gauss_stats=self.gmap.stats())
                except Exception as e:
                    SH.put(gauss_stats={"error": f"{type(e).__name__}: {e}"})
        if self.renderer and self._tick % self.frame_every == 0:
            self._render()
        if self._tick % (self.frame_every * 2) == 0:
            st = self._stereo()
            if st:
                SH.stereo = st
            # 双目 → 立体匹配 → 视差 → 深度
            try:
                l, r = self.sdk.stereo_jpeg(240, 135)
                if l is not None and r is not None:
                    disp, depth, dstats = stereo_pipeline(l, r, baseline_m=0.09,
                                                          fovy_deg=58.0,
                                                          max_disp=32, block=5)
                    dd = np.where(np.isfinite(depth), depth, 0.0)
                    SH.put(depth=[[round(float(v), 2) for v in row[::2]]
                                  for row in dd[::2]],
                           depth_stats=dstats)
                    self._stereo_imgs = (l, r)
                    self._build_gaussians(l, depth, cloud)
            except Exception as e:
                SH.put(depth_stats={"error": f"{type(e).__name__}: {e}"})
            dg = self._dog()
            if dg:
                SH.dog = dg

    def _metrics(self, pose: Dict) -> Dict:
        goal = SH.state.get("goal") or self.spec.goal
        return {
            "dist_to_goal": round(math.hypot(pose["x"] - goal[0], pose["y"] - goal[1]), 3),
            "plans": len(self.nav.plans),
            "moves": self.nav.stats["moves"],
            "blocked": self.nav.stats["blocked"],
            "validated": self.nav.stats["validated"],
            "rejected": self.nav.stats["rejected"],
            "scans": len(self.nav.scans),
            "free": int((self.nav.grid.data == 1).sum()),
            "occ": int((self.nav.grid.data == 2).sum()),
            "unknown": int((self.nav.grid.data == 0).sum()),
        }

    def _memory_view(self) -> Dict:
        try:
            summ = self.memory.summary()
            return {
                "waypoints": summ.get("this_session_waypoints"),
                "total_db": summ.get("total_db_waypoints"),
                "sessions": summ.get("total_sessions"),
                "traveled_m": summ.get("traveled_m"),
                "extent_m": summ.get("extent_m"),
                "env_changes": summ.get("env_changes"),
                "narrowest": summ.get("narrowest"),
                "named": self.waypoints,
                "recent": [w.to_dict() for w in self.memory.history(6)],
            }
        except Exception:
            return {}

    def _build_gaussians(self, left: np.ndarray, depth: np.ndarray,
                         cloud) -> None:
        """把这一帧的双目深度 + 激光雷达点变成高斯，累积并渲染。"""
        if self._tick % self._gs_every != 0:
            return
        try:
            cid = mujoco.mj_name2id(self.sdk.model, mujoco.mjtObj.mjOBJ_CAMERA,
                                    "eye_left")
            if cid < 0:
                return
            cpos = self.sdk.data.cam_xpos[cid].copy()
            cR = self.sdk.data.cam_xmat[cid].reshape(3, 3).copy()
            H, W = depth.shape
            f = (H / 2.0) / math.tan(math.radians(58.0) / 2.0)
            cx, cy = W / 2.0, H / 2.0
            g1 = gs_builder.gaussians_from_stereo(depth, left, f, cx, cy,
                                                  cpos, cR, stride=3)
            g2 = gs_builder.gaussians_from_lidar(
                np.array(cloud, dtype=np.float32) if cloud else None,
                left, f, cx, cy, cpos, cR)
            chunk = np.concatenate([g1, g2], axis=0) if len(g1) or len(g2) else None
            if chunk is None or len(chunk) == 0:
                return
            self.gs_chunks.append(chunk)
            # 控制总量：超了就丢最早的
            total = sum(len(c) for c in self.gs_chunks)
            while total > self.gs_max and len(self.gs_chunks) > 1:
                total -= len(self.gs_chunks.pop(0))
            allg = np.concatenate(self.gs_chunks, axis=0)
            view = gs_builder.view_matrix(cpos, cR)
            jpg, st = gs_render.render(allg, view, 640, 360)
            if jpg:
                SH.gs_jpg = jpg
            SH.put(gs_stats={"gaussians": int(len(allg)),
                             "chunks": len(self.gs_chunks),
                             **{k: v for k, v in st.items() if k != "n"}})
        except Exception as e:
            SH.put(gs_stats={"error": f"{type(e).__name__}: {e}"})

    def _dog(self) -> Optional[bytes]:
        """贴身跟拍机器狗本体（看腿和姿态怎么动）。"""
        try:
            from PIL import Image

            if self.renderer is None:
                return None
            cam = mujoco.MjvCamera()
            cam.type = mujoco.mjtCamera.mjCAMERA_FREE
            p = self.sdk.get_pose()["odom"]
            cam.lookat[:] = [p["x"], p["y"], 0.22]
            # 机位跟着机器人朝向转，永远从侧前方看它的腿
            cam.azimuth = math.degrees(p["yaw"]) - 55
            cam.elevation = -12
            cam.distance = 1.15
            self.renderer.update_scene(self.sdk.data, cam)
            buf = io.BytesIO()
            Image.fromarray(self.renderer.render()).save(buf, "JPEG", quality=78)
            return buf.getvalue()
        except Exception:
            return None

    def _stereo(self) -> Optional[bytes]:
        try:
            from PIL import Image

            l, r = self.sdk.stereo_jpeg(480, 270)
            if l is None or r is None:
                return None
            import numpy as np

            pair = np.concatenate([l, r], axis=1)
            buf = io.BytesIO()
            Image.fromarray(pair).save(buf, "JPEG", quality=72)
            return buf.getvalue()
        except Exception:
            return None

    def _render(self) -> None:
        try:
            from PIL import Image

            cam = mujoco.MjvCamera()
            cam.type = mujoco.mjtCamera.mjCAMERA_FREE
            p = self.sdk.get_pose()["odom"]
            cam.lookat[:] = [p["x"], p["y"], 0.25]
            cam.distance, cam.azimuth, cam.elevation = 2.4, 140, -25
            self.renderer.update_scene(self.sdk.data, cam)
            buf = io.BytesIO()
            Image.fromarray(self.renderer.render()).save(buf, "JPEG", quality=70)
            SH.frame = buf.getvalue()
        except Exception:
            pass

    # ---------- LLM 决策 ----------
    def _obs_text(self, goal) -> str:
        p = self.sdk.get_pose()["odom"]
        sec = self.sdk._lidar_sectors()
        m = self._metrics(p)
        return (f"目标 {goal}\n"
                f"位姿 x={p['x']:+.2f} y={p['y']:+.2f} yaw={p['yaw']:+.2f}\n"
                f"雷达5扇区(m) {json.dumps(sec, ensure_ascii=False)}\n"
                f"地图 free={m['free']} occ={m['occ']} unknown={m['unknown']}\n"
                f"距目标 {m['dist_to_goal']}m")

    def _llm_decide(self, goal, history: List[Dict]) -> Dict:
        """让 GPT-6.1-sol 决定下一步；失败则返回 None。"""
        tools = "\n".join(f"- {s['name']}: {s['desc']}" for s in SKILLS)
        sysmsg = (
            "你是 Vbot 机器狗的决策大脑。你要指挥它到达目标。\n"
            f"可用工具：\n{tools}\n\n"
            "决策原则：\n"
            "1. 目标点离得远就用 navigate_to（内部会做激光雷达建图+A*规划+遇阻重规划）\n"
            "2. 不确定周围情况就先 look\n"
            "3. 到达后输出 done\n\n"
            "只输出 JSON，格式：\n"
            '{"why":"你为什么这么决策（一句话）","tool":"工具名","args":{...}}\n'
            '或 {"why":"...","done":true}')
        msgs = [{"role": "system", "content": sysmsg}]
        for h in history[-6:]:
            msgs.append(h)
        msgs.append({"role": "user", "content": self._obs_text(goal) + "\n请决策。"})
        raw = self.llm.chat(msgs, max_tokens=400)
        t = raw.strip().replace("```json", "").replace("```", "").strip()
        i, j = t.find("{"), t.rfind("}")
        if i < 0 or j < 0:
            raise ValueError(f"LLM 输出不是 JSON: {raw[:120]}")
        return json.loads(t[i:j + 1])

    # ---------- 主流程 ----------
    def run(self, goal, instruction: str = "") -> None:
        self.waypoints = self.memory.named_points()
        self.nav.stop_requested = False
        SH.put(estop=False, phase="planning", goal=list(goal),
               start=list(self.spec.start[:2]),
               obstacles=[[o.kind, o.x, o.y, o.sx, o.sy] for o in self.spec.obstacles],
               person=list(self.spec.person) if self.spec.person else None,
               room={"w": self.spec.w, "h": self.spec.h},
               llm_model=(self.llm.model if self.llm else "离线引擎"),
               error=None)
        SH.log_llm({"t": round(time.time() - self.t0, 2), "role": "user",
                    "content": instruction or f"导航到 {goal}"})

        # 探测 LLM 是否可达（只探一次）
        llm_ok = False
        if self.llm and self.llm.available:
            try:
                self.llm.chat([{"role": "user", "content": "只回答 OK"}], max_tokens=8)
                llm_ok = True
            except Exception as e:
                SH.put(llm_status=f"unreachable: {type(e).__name__}")
                SH.log_llm({"t": round(time.time() - self.t0, 2), "role": "system",
                            "content": f"LLM 不可达（{type(e).__name__}），降级到离线引擎"})
        if self.llm and not llm_ok and SH.state.get("llm_status") == "unknown":
            SH.put(llm_status="unreachable")
        if not self.llm:
            SH.put(llm_status="offline")
        elif llm_ok:
            SH.put(llm_status="connected")

        history: List[Dict] = []
        for step in range(8):
            if SH.state.get("phase") == "stopped":
                break
            # ---- 决策 ----
            if llm_ok:
                try:
                    act = self._llm_decide(goal, history)
                    SH.log_llm({"t": round(time.time() - self.t0, 2), "role": "llm",
                                "content": act.get("why", ""), "tool": act.get("tool"),
                                "args": act.get("args"), "done": act.get("done", False)})
                except Exception as e:
                    SH.log_llm({"t": round(time.time() - self.t0, 2), "role": "system",
                                "content": f"LLM 调用失败: {type(e).__name__}，改用离线决策"})
                    act = {"tool": "navigate_to",
                           "args": {"x": goal[0], "y": goal[1], "world": True},
                           "why": "LLM 不可用，直接导航到目标"}
            else:
                act = {"tool": "navigate_to",
                       "args": {"x": goal[0], "y": goal[1], "world": True},
                       "why": "离线引擎：直接导航到目标（LLM 未连接）"}

            if act.get("done"):
                SH.put(phase="done")
                break

            tool = act.get("tool")
            args = act.get("args") or {}
            SH.put(phase="scanning" if tool == "look" else "moving")

            # ---- 执行 ----
            if tool == "navigate_to":
                gx = float(args.get("x", goal[0]))
                gy = float(args.get("y", goal[1]))
                if not args.get("world", True):
                    p = self.sdk.get_pose()["odom"]
                    ca, sa = math.cos(p["yaw"]), math.sin(p["yaw"])
                    gx, gy = (p["x"] + gx * ca - gy * sa, p["y"] + gx * sa + gy * ca)
                res = self.nav.goto((gx, gy), max_replans=4)
                brief = {k: res.get(k) for k in
                         ("ok", "error_m", "attempts", "final", "goal_snapped")}
                ok = bool(res.get("ok"))
            elif tool == "look":
                lk = self.sdk.look()
                brief = {"sectors": lk.get("sectors"), "persons": lk.get("persons")}
                ok = True
            elif tool == "get_pose":
                brief = self.sdk.get_pose()
                ok = True
            else:
                brief = {"skipped": f"监控平台未接 {tool}"}
                ok = False

            SH.log_llm({"t": round(time.time() - self.t0, 2), "role": "result",
                        "tool": tool, "ok": ok, "result": brief})
            history.append({"role": "assistant",
                            "content": json.dumps(act, ensure_ascii=False)})
            history.append({"role": "user",
                            "content": "结果：" + json.dumps(brief, ensure_ascii=False,
                                                           default=str)[:500]})
            if self.nav.stop_requested:
                SH.put(phase="stopped")
                break
            p = self.sdk.get_pose()["odom"]
            if math.hypot(p["x"] - goal[0], p["y"] - goal[1]) < 0.45:
                SH.put(phase="done")
                break
        # 急停优先：不要把 stopped 覆盖成 done/idle
        cur = SH.state.get("phase")
        if cur not in ("stopped", "done"):
            SH.put(phase="idle")

    def close(self) -> None:
        try:
            self.sdk.close()
        except Exception:
            pass
        if self.renderer:
            try:
                self.renderer.close()
            except Exception:
                pass


def worker(scenario: str, motion_mode: str, use_llm: bool, model: str,
           endpoint: str, step_delay: float, auto_goal: Optional[List[float]]) -> None:
    while True:
        m = SH.mission
        if m is None:
            time.sleep(0.2)
            continue
        SH.mission = None
        SH.running = True
        try:
            mission = Mission(scenario, motion_mode, use_llm, model, endpoint,
                              step_delay)
            SH.mission_obj = mission
            goal = m.get("goal") or auto_goal or list(mission.spec.goal)
            # 目标可以是命名航点
            if isinstance(goal, str):
                pt = mission.memory.get_point(goal)
                if pt:
                    goal = [pt["x"], pt["y"]]
                else:
                    goal = list(mission.spec.goal)
            mission.run(tuple(goal), m.get("instruction", ""))
            mission.close()
        except Exception as e:
            import traceback
            SH.put(phase="idle", error=f"{type(e).__name__}: {e}")
            SH.log_llm({"t": 0, "role": "system",
                        "content": f"任务异常 {type(e).__name__}: {e}"})
            traceback.print_exc()
        SH.running = False


# ==================== HTTP ====================
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                with open(HTML_PATH, "rb") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            except FileNotFoundError:
                self._send(404, b"monitor.html missing", "text/plain")
            return
        if self.path.startswith("/api/state"):
            self._send(200, json.dumps(SH.snapshot(), ensure_ascii=False,
                                       default=str).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/gs.jpg"):
            b = getattr(SH, "gs_jpg", None)
            if b:
                self._send(200, b, "image/jpeg")
            else:
                self._send(204, b"", "image/jpeg")
            return
        if self.path.startswith("/api/dog.jpg"):
            b = getattr(SH, "dog", None)
            if b:
                self._send(200, b, "image/jpeg")
            else:
                self._send(204, b"", "image/jpeg")
            return
        if self.path.startswith("/api/stereo.jpg"):
            b = getattr(SH, "stereo", None)
            if b:
                self._send(200, b, "image/jpeg")
            else:
                self._send(204, b"", "image/jpeg")
            return
        if self.path.startswith("/api/memory"):
            self._send(200, json.dumps(SH.state.get("memory", {}),
                                       ensure_ascii=False, default=str).encode(),
                       "application/json; charset=utf-8")
            return
        if self.path.startswith("/api/frame.jpg"):
            if SH.frame:
                self._send(200, SH.frame, "image/jpeg")
            else:
                self._send(204, b"", "image/jpeg")
            return
        if self.path.startswith("/api/scenarios"):
            self._send(200, json.dumps(
                {k: {"goal": list(v.goal), "start": list(v.start[:2]),
                     "w": v.w, "h": v.h} for k, v in SCENARIOS.items()},
                ensure_ascii=False).encode(), "application/json")
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n).decode() or "{}")
        except Exception as e:
            self._send(400, json.dumps({"error": str(e)}).encode(),
                       "application/json")
            return

        # ---- 命名航点：记住当前位置 / 指定坐标 ----
        if self.path.startswith("/api/waypoint"):
            m = SH.mission_obj
            if m is None:
                self._send(409, json.dumps({"error": "平台未就绪"}).encode(),
                           "application/json")
                return
            name = str(body.get("name") or "").strip()
            if not name:
                self._send(400, json.dumps({"error": "name 不能为空"}).encode(),
                           "application/json")
                return
            if body.get("here", True):
                p = m.sdk.get_pose()["odom"]
                x, y, yaw = p["x"], p["y"], p["yaw"]
            else:
                x, y, yaw = float(body["x"]), float(body["y"]), body.get("yaw")
            m.memory.save_point(name, x, y, yaw, body.get("note", ""))
            m.waypoints = m.memory.named_points()
            SH.put(memory=m._memory_view())
            SH.log_llm({"t": round(time.time() - m.t0, 2), "role": "system",
                        "content": f"已记住航点「{name}」= ({x:+.2f}, {y:+.2f})"})
            self._send(200, json.dumps({"ok": True, "name": name,
                                        "x": x, "y": y}).encode(),
                       "application/json")
            return

        # ---- 动作：表情 / 语音 / 站立 ----
        if self.path.startswith("/api/action"):
            m = SH.mission_obj
            if m is None:
                self._send(409, json.dumps({"error": "平台未就绪"}).encode(),
                           "application/json")
                return
            kind = body.get("kind")
            try:
                if kind == "emotion":
                    r = m.sdk.emotion(int(body.get("id", 19)),
                                      int(body.get("duration_ms", 2500)))
                elif kind == "speak":
                    r = m.sdk.speak(str(body.get("text", "")), 1)
                elif kind == "stand":
                    r = m.sdk.stand()
                elif kind == "lie":
                    r = m.sdk.lie_down()
                else:
                    self._send(400, json.dumps({"error": f"未知动作 {kind}"}).encode(),
                               "application/json")
                    return
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}).encode(),
                           "application/json")
                return
            SH.log_llm({"t": round(time.time() - m.t0, 2), "role": "result",
                        "tool": f"action:{kind}", "ok": bool(r.get("ok")),
                        "result": r})
            self._send(200, json.dumps(r, ensure_ascii=False, default=str).encode(),
                       "application/json")
            return

        # ---- 急停：立即打断导航 + 机器人停下 ----
        if self.path.startswith("/api/estop"):
            m = SH.mission_obj
            SH.put(estop=True, phase="stopped")
            if m is not None:
                m.nav.stop_requested = True
                try:
                    m.sdk.halt()
                except Exception:
                    try:
                        m.sdk._halt_legs()
                    except Exception:
                        pass
            SH.log_llm({"t": round(time.time() - (m.t0 if m else 0), 2),
                        "role": "system",
                        "content": "🛑 急停已触发：导航中断，机器人停止"})
            self._send(200, json.dumps({"ok": True, "estop": True}).encode(),
                       "application/json")
            return

        if self.path.startswith("/api/resume"):
            m = SH.mission_obj
            SH.put(estop=False, phase="idle")
            if m is not None:
                m.nav.stop_requested = False
            SH.log_llm({"t": round(time.time() - (m.t0 if m else 0), 2),
                        "role": "system", "content": "急停已解除，可以继续下发任务"})
            self._send(200, json.dumps({"ok": True, "estop": False}).encode(),
                       "application/json")
            return

        if not self.path.startswith("/api/mission"):
            self._send(404, b"not found", "text/plain")
            return
        if SH.running:
            self._send(409, json.dumps({"error": "任务运行中"}).encode(),
                       "application/json")
            return
        SH.mission = body
        self._send(200, json.dumps({"ok": True}).encode(), "application/json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--scenario", default="room")
    ap.add_argument("--motion-mode", default="kinematic",
                    choices=["kinematic", "gait", "policy"])
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--model", default="gpt-6.1-sol")
    ap.add_argument("--endpoint", default=os.environ.get("LLM_ENDPOINT", ""))
    ap.add_argument("--step-delay", type=float, default=0.03)
    ap.add_argument("--auto", action="store_true", help="启动后立刻跑默认任务")
    args = ap.parse_args()

    use_llm = (not args.no_llm) and bool(os.environ.get("OPENDEV_KEY"))
    t = threading.Thread(target=worker, daemon=True,
                         args=(args.scenario, args.motion_mode, use_llm,
                               args.model, args.endpoint or
                               "https://api.openai-next.com/v1", args.step_delay,
                               None))
    t.start()

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[monitor] http://{args.host}:{args.port}/  场景={args.scenario} "
          f"motion={args.motion_mode} LLM={'开' if use_llm else '关'}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
