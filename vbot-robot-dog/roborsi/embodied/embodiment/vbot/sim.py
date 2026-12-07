"""Vbot 仿真环境：让完整框架在没有真机时也能端到端跑通并验证。

设计原则：**不改 skills 与安全逻辑**。
  SimVbot 实现与 VbotSDK 完全相同的公开方法签名，
  通过 VbotEnv(config["sdk_factory"]) 注入，
  所以 navigate 的 0.30m 硬限、0.45m 拒绝、0.38m 急停、充电拦截
  全部走的是同一份真实代码。

世界：矩形房间 + 若干障碍箱 + 一个会走动的人。
感知：雷达按 5 扇区做射线投射；相机渲染合成画面（人的位置/大小随角度与距离变化）。

用法：
    python3 -m roborsi.embodied.embodiment.vbot.sim --task "向前走 1 米" --steps 8
    python3 -m roborsi.embodied.embodiment.vbot.sim --scene corridor
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

SECTORS = ("far_left", "left", "center", "right", "far_right")
_BOUNDS = (-180, -45, -15, 15, 45, 180)
SECTOR_SAMPLES = 15          # 每扇区采样射线数
RAY_STEP = 0.03              # 射线步进（米）
MAX_RANGE = 20.0


# ==================== 世界 ====================
@dataclass
class Box:
    x: float
    y: float
    w: float
    h: float

    def contains(self, px: float, py: float) -> bool:
        return (self.x - self.w / 2 <= px <= self.x + self.w / 2
                and self.y - self.h / 2 <= py <= self.y + self.h / 2)


@dataclass
class Person:
    x: float
    y: float
    vx: float = 0.60
    radius: float = 0.22
    t0: float = field(default_factory=time.time)

    def pos(self, now: Optional[float] = None) -> Tuple[float, float]:
        now = now or time.time()
        dt = now - self.t0
        # 左右缓慢来回，保证 scene_change 能看到变化
        span = 1.6
        return self.x + span * math.sin(dt * 0.9), self.y


class SimWorld:
    """矩形房间 + 障碍 + 走动的人。"""

    SCENES = {
        "room": dict(w=6.0, h=5.0, boxes=[
            Box(2.2, 1.6, 0.7, 0.7), Box(3.6, 3.2, 0.6, 0.9), Box(1.2, 4.0, 1.0, 0.4)]),
        "corridor": dict(w=7.0, h=1.7, boxes=[
            Box(2.0, 0.45, 0.4, 0.5), Box(4.2, 1.25, 0.4, 0.5)]),
        "tight": dict(w=4.0, h=3.0, boxes=[
            Box(1.6, 1.2, 0.9, 0.9), Box(2.6, 2.0, 0.8, 0.7), Box(1.2, 2.2, 0.6, 0.6)]),
        # 正前方 0.85m 处一堵墙段，必须转向绕行
        "blocked": dict(w=5.0, h=4.0, boxes=[
            Box(1.25, 0.0, 0.45, 1.6), Box(3.2, 1.4, 0.8, 0.8)]),
    }

    def __init__(self, scene: str = "room", seed: int = 0) -> None:
        cfg = self.SCENES.get(scene, self.SCENES["room"])
        self.w = cfg["w"]
        self.h = cfg["h"]
        self.boxes: List[Box] = list(cfg["boxes"])
        self.rng = np.random.default_rng(seed)
        self.person = Person(self.w * 0.72, self.h * 0.5)
        self.bounds = (-self.w / 2, self.w / 2, -self.h / 2, self.h / 2)

    # ---------------- 几何 ----------------
    def free(self, x: float, y: float, margin: float = 0.0) -> bool:
        x0, x1, y0, y1 = self.bounds
        if not (x0 + margin <= x <= x1 - margin and y0 + margin <= y <= y1 - margin):
            return False
        for b in self.boxes:
            if b.contains(x, y) or (
                b.x - b.w / 2 - margin <= x <= b.x + b.w / 2 + margin
                and b.y - b.h / 2 - margin <= y <= b.y + b.h / 2 + margin
            ):
                return False
        return True

    def cast(self, x: float, y: float, ang: float,
             max_range: float = MAX_RANGE) -> float:
        """单条射线到最近障碍的距离。"""
        ca, sa = math.cos(ang), math.sin(ang)
        d = 0.0
        while d < max_range:
            d += RAY_STEP
            px, py = x + ca * d, y + sa * d
            if not self.free(px, py):
                return max(0.05, d - RAY_STEP)
        return max_range

    def sectors(self, x: float, y: float, yaw: float) -> Dict[str, Optional[float]]:
        out: Dict[str, Optional[float]] = {}
        for i, name in enumerate(SECTORS):
            lo, hi = _BOUNDS[i], _BOUNDS[i + 1]
            best = MAX_RANGE
            for a in np.linspace(lo, hi, SECTOR_SAMPLES, endpoint=False):
                # 雷达 y 轴朝左：角度取负
                rel_deg = a + (hi - lo) / SECTOR_SAMPLES / 2
                r = self.cast(x, y, yaw - math.radians(rel_deg))
                # 与真实 SDK 一致：自身遮挡按"后方+近距"排除，不用全局下限
                if r < 0.70 and abs(rel_deg) > 110:
                    continue
                if 0.15 <= r <= MAX_RANGE:
                    best = min(best, r)
            out[name] = round(best, 2) if best < MAX_RANGE else 20.0
        out["n_points"] = sum(1 for v in out.values() if isinstance(v, (int, float)))
        return out

    def person_bearing(self, x: float, y: float, yaw: float) -> Tuple[float, float]:
        """人的相对角度（度，左正）与距离。"""
        px, py = self.person.pos()
        dx, dy = px - x, py - y
        dist = math.hypot(dx, dy)
        world = math.atan2(dy, dx)
        rel = (world - yaw + math.pi) % (2 * math.pi) - math.pi
        return math.degrees(rel), dist


# ==================== 仿真 SDK（与 VbotSDK 同签名）====================
class SimVbot:
    """模拟机器狗。安全逻辑与真机 SDK 保持同一套常量。"""

    MAX_STEP_M = 0.30
    HARD_STOP_M = 0.45
    START_GAP_M = 1.00
    MAX_VX = 0.15
    MAX_WZ = 0.45

    def __init__(self, scene: str = "room", start=(0.0, 0.0, 0.0),
                 soc: float = 78.0, charging: bool = False) -> None:
        self.world = SimWorld(scene)
        self.x, self.y, self.yaw = start
        self.soc = soc
        self.charging = charging
        self.posture = "STANDING"
        self.action = "RL_TROT"
        self.trips: List[Dict[str, Any]] = []
        self._calls: List[str] = []

    # ---------- 状态 ----------
    def get_pose(self) -> Dict[str, Any]:
        return {
            "odom": {"x": round(self.x, 3), "y": round(self.y, 3),
                     "yaw": round(self.yaw, 3)},
            "posture": self.posture,
            "motion": "IDLE",
            "action": self.action,
            "soc_percent": f"{self.soc:.1f}",
            "charging": self.charging,
        }

    def look(self) -> Dict[str, Any]:
        sec = self.world.sectors(self.x, self.y, self.yaw)
        deg, dist = self.world.person_bearing(self.x, self.y, self.yaw)
        visible = dist < 8.0 and abs(deg) < 55
        return {"sectors": sec, "persons": 1 if visible else 0,
                "person_score": 0.82 if visible else 0.0}

    # ---------- 相机 ----------
    def camera_jpeg(self, channel: int = 0, width: int = 960,
                    height: int = 540, quality: int = 82) -> Optional[np.ndarray]:
        """合成画面：地面 + 左右墙按雷达距离画竖条 + 人按方位画色块。"""
        W, H = max(160, width), max(90, height)
        img = np.zeros((H, W, 3), dtype=np.uint8)
        img[:, :] = (40, 45, 55)
        # 地平线
        horizon = int(H * 0.55)
        img[horizon:, :] = (70, 75, 85)
        sec = self.world.sectors(self.x, self.y, self.yaw)
        # 五个扇区映射成五段竖条，距离越近越高
        for i, name in enumerate(SECTORS):
            d = sec.get(name) or 20.0
            frac = float(np.clip(1.0 - min(d, 6.0) / 6.0, 0.0, 1.0))
            x0 = int(W * i / 5)
            x1 = int(W * (i + 1) / 5)
            top = int(horizon - frac * (horizon * 0.85))
            shade = int(120 + 100 * (1 - frac))
            img[top:horizon, x0:x1] = (shade, shade, shade)
        # 人
        deg, dist = self.world.person_bearing(self.x, self.y, self.yaw)
        if dist < 8.0 and abs(deg) < 55:
            cx = int(W * (0.5 + deg / 110.0))
            hh = int(H * float(np.clip(0.55 * (3.0 / max(dist, 0.6)), 0.10, 0.70)))
            ww = max(6, hh // 3)
            top = horizon + int(H * 0.06) - hh
            x0, x1 = max(0, cx - ww), min(W, cx + ww)
            y0, y1 = max(0, top), min(H, horizon + int(H * 0.06))
            if x1 > x0 and y1 > y0:
                img[y0:y1, x0:x1] = (60, 160, 235)
        return img

    def detect_persons(self, img, host: str = "", port: int = 0) -> Tuple[int, float]:
        deg, dist = self.world.person_bearing(self.x, self.y, self.yaw)
        if dist < 8.0 and abs(deg) < 55:
            return 1, round(float(np.clip(1.0 - dist / 10.0, 0.3, 0.95)), 3)
        return 0, 0.0

    # ---------- 运动（与真机同规则）----------
    def navigate(self, dx: float, dy: float = 0.0, yaw: float = 0.0,
                 max_xvel: float = 0.12, stop_distance: float = 0.15) -> Dict[str, Any]:
        self._calls.append(f"navigate({dx},{dy})")
        if self.charging:
            return {"ok": False, "reason": "charging_blocked",
                    "detail": "充电中，官方 RCP 禁止机身运动"}

        sec = self.world.sectors(self.x, self.y, self.yaw)
        front = sec.get("center")
        if front is not None and front < self.HARD_STOP_M:
            return {"ok": False, "reason": "insufficient_clearance",
                    "front_m": front,
                    "detail": f"正前方 {front:.2f}m < {self.HARD_STOP_M}m"}

        dist = math.hypot(dx, dy)
        if dist > self.MAX_STEP_M:
            k = self.MAX_STEP_M / dist
            dx, dy = dx * k, dy * k
        target = math.hypot(dx, dy)

        # 局部 → 世界
        ca, sa = math.cos(self.yaw), math.sin(self.yaw)
        wx, wy = dx * ca - dy * sa, dx * sa + dy * ca

        # 逐步前进，每步检查前方余量（模拟行进中避障）
        steps = max(1, int(target / 0.02))
        moved = 0.0
        stop_reason = ""
        for _ in range(steps):
            nx, ny = self.x + wx / steps, self.y + wy / steps
            if not self.world.free(nx, ny, margin=0.18):
                stop_reason = "emergency_stop: 前方余量不足或撞到障碍"
                break
            self.x, self.y = nx, ny
            moved += target / steps
            self.soc = max(0.0, self.soc - 0.004)

        ok = (moved >= target - 0.06) and not stop_reason
        self.trips.append({"kind": "navigate", "want": round(target, 3),
                           "moved": round(moved, 3), "ok": ok,
                           "reason": stop_reason or None})
        return {"ok": ok, "moved_m": round(moved, 3), "target_m": round(target, 3),
                "sectors_after": self.world.sectors(self.x, self.y, self.yaw),
                "pose_after": self.get_pose()["odom"],
                "reason": stop_reason or None}

    def turn(self, angle_rad: float) -> Dict[str, Any]:
        self._calls.append(f"turn({angle_rad})")
        if self.charging:
            return {"ok": False, "reason": "charging_blocked"}
        sec = self.world.sectors(self.x, self.y, self.yaw)
        near = min([v for v in sec.values() if isinstance(v, (int, float))], default=9.9)
        if near < 0.30:
            return {"ok": False, "reason": "insufficient_space", "nearest_m": near}
        ang = max(-1.2, min(1.2, float(angle_rad)))
        self.yaw = (self.yaw + ang + math.pi) % (2 * math.pi) - math.pi
        self.soc = max(0.0, self.soc - 0.001)
        self.trips.append({"kind": "turn", "want": round(ang, 3)})
        return {"ok": True, "turned_rad": round(ang, 3), "target_rad": round(ang, 3)}

    def stop(self) -> Dict[str, Any]:
        return {"ok": True}

    def stand(self) -> Dict[str, Any]:
        self.posture = "STANDING"
        self.action = "RL_TROT"
        return {"ok": True, "posture": self.posture}

    def lie_down(self) -> Dict[str, Any]:
        self.posture = "LYING"
        self.action = "QUIET_PASSIVE"
        return {"ok": True, "posture": self.posture}

    def speak(self, text: str, mode: int = 1) -> Dict[str, Any]:
        self._calls.append(f"speak({text[:20]})")
        return {"ok": True}

    def emotion(self, emotion_id: int, duration_ms: int = 2500) -> Dict[str, Any]:
        self._calls.append(f"emotion({emotion_id})")
        return {"ok": True}

    def ear_light(self, r: int = 0, g: int = 255, b: int = 128,
                  mode: int = 2, duration_ms: int = 2000) -> Dict[str, Any]:
        return {"ok": True}

    def close(self) -> None:
        pass


# ==================== 仿真 Backend ====================
def make_sim_backend(scene: str = "room", soc: float = 78.0,
                     charging: bool = False):
    """返回一个已注册了 vbot-sim 的 Backend 实例。"""
    from roborsi.embodied.agent_loop.env import register
    from roborsi.embodied.embodiment.vbot.backend import VbotBackend
    from roborsi.embodied.embodiment.vbot.env import VbotEnv

    class SimBackend(VbotBackend):
        name = "vbot-sim"

        def make_env(self, task: str, config: Optional[Dict] = None):
            cfg = dict(config or {})
            cfg.setdefault("sdk_factory",
                           lambda: SimVbot(scene=scene, soc=soc, charging=charging))
            cfg.setdefault("memory_db", "/tmp/vbot_sim_memory.db")
            return VbotEnv(task, config=cfg)

    register("vbot-sim", lambda: SimBackend())
    return SimBackend()


def main() -> int:
    ap = argparse.ArgumentParser(description="Vbot 仿真")
    ap.add_argument("--task", default="向前走 1 米")
    ap.add_argument("--scene", default="room", choices=list(SimWorld.SCENES))
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--soc", type=float, default=78.0)
    ap.add_argument("--charging", action="store_true")
    ap.add_argument("--llm", action="store_true", help="用 LLM（默认离线引擎）")
    ap.add_argument("--endpoint", default=os.environ.get("LLM_ENDPOINT", ""))
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    from roborsi.embodied.embodiment.vbot.agent import OpenDevLLM, engineer_loop

    backend = make_sim_backend(scene=args.scene, soc=args.soc,
                               charging=args.charging)
    env = backend.make_env(args.task)
    print("=" * 66)
    print(f"SIM | scene={args.scene} task={args.task} "
          f"soc={args.soc} charging={args.charging}")
    print("=" * 66)
    llm = None
    if args.llm:
        llm = OpenDevLLM(base=args.endpoint) if args.endpoint else OpenDevLLM()
    try:
        env.reset(seed=0)
        out = engineer_loop(llm, env, max_steps=args.steps, offline=not args.llm)
    finally:
        env.close()

    if args.log:
        with open(args.log, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2, default=str)
        print(f"\n日志 → {args.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
