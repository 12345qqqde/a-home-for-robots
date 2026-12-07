"""长期雷达空间记忆（SQLite 持久化）。

存什么：
  * 每个路点：位姿(x,y,yaw) + 该点雷达 5 扇区快照 + 动作 + 时间
  * 按 session 分组，跨进程/跨重启都能读

用来干什么：
  * 回溯：走过的路能原路返回
  * 环境变化：同一位置前后雷达对比
  * 问答：某个位置当时看到什么、哪里最窄
  * 巡检覆盖统计

设计取舍：
  雷达是 5 扇区而不是全点云 —— 9600 点/帧 × 5Hz 存不起，5 扇区够做决策与复盘。
  需要原始点云时另存 npz（可选，默认关）。
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

DB_PATH = os.environ.get("VBOT_MEMORY_DB", "/tmp/vbot_memory.db")
SECTORS = ("far_left", "left", "center", "right", "far_right")


@dataclass
class Waypoint:
    id: int
    session: str
    ts: float
    x: Optional[float]
    y: Optional[float]
    yaw: Optional[float]
    sectors: Dict[str, Optional[float]]
    action: str
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id, "ts": round(self.ts, 1),
            "x": None if self.x is None else round(self.x, 2),
            "y": None if self.y is None else round(self.y, 2),
            "yaw": None if self.yaw is None else round(self.yaw, 2),
            "sectors": {k: v for k, v in self.sectors.items()},
            "action": self.action, "note": self.note,
        }


class SpatialMemory:
    """SQLite 长期记忆。"""

    def __init__(self, path: str = DB_PATH, session: Optional[str] = None) -> None:
        self.path = path
        self.session = session or time.strftime("s%Y%m%d_%H%M%S")
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._init()

    def _init(self) -> None:
        self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS waypoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session TEXT NOT NULL,
            ts REAL NOT NULL,
            x REAL, y REAL, yaw REAL,
            sectors TEXT,
            action TEXT,
            note TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_wp_session ON waypoints(session, id);
        CREATE INDEX IF NOT EXISTS idx_wp_ts ON waypoints(ts);
        CREATE TABLE IF NOT EXISTS named_points (
            name TEXT PRIMARY KEY,
            x REAL, y REAL, yaw REAL,
            note TEXT, ts REAL
        );
        """)
        self._conn.commit()

    # ---------------- 写入 ----------------
    def record(self, pose: Optional[Dict], sectors: Optional[Dict],
               action: str = "", note: str = "") -> int:
        pose = pose or {}
        clean = {k: (sectors or {}).get(k) for k in SECTORS} if sectors else {}
        cur = self._conn.execute(
            "INSERT INTO waypoints(session,ts,x,y,yaw,sectors,action,note)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (self.session, time.time(), pose.get("x"), pose.get("y"), pose.get("yaw"),
             json.dumps(clean, ensure_ascii=False), action, note))
        self._conn.commit()
        return int(cur.lastrowid)

    # ---------------- 命名航点（点对点移动）----------------
    def save_point(self, name: str, x: float, y: float,
                   yaw: Optional[float] = None, note: str = "") -> None:
        """给一个位置起名字，之后可以直接"去 A 点"。"""
        self._conn.execute(
            "INSERT INTO named_points(name,x,y,yaw,note,ts) VALUES(?,?,?,?,?,?)"
            " ON CONFLICT(name) DO UPDATE SET x=excluded.x, y=excluded.y,"
            " yaw=excluded.yaw, note=excluded.note, ts=excluded.ts",
            (name, x, y, yaw, note, time.time()))
        self._conn.commit()

    def named_points(self) -> Dict[str, Any]:
        cur = self._conn.execute("SELECT name,x,y,yaw,note FROM named_points")
        return {r[0]: {"x": r[1], "y": r[2], "yaw": r[3], "note": r[4]}
                for r in cur.fetchall()}

    def get_point(self, name: str) -> Optional[Dict[str, Any]]:
        cur = self._conn.execute(
            "SELECT x,y,yaw,note FROM named_points WHERE name=?", (name,))
        r = cur.fetchone()
        return {"x": r[0], "y": r[1], "yaw": r[2], "note": r[3]} if r else None

    # ---------------- 读取 ----------------
    def _row(self, r) -> Waypoint:
        try:
            sec = json.loads(r[6] or "{}")
        except json.JSONDecodeError:
            sec = {}
        return Waypoint(r[0], r[1], r[2], r[3], r[4], r[5], sec, r[7] or "", r[8] or "")

    def history(self, n: int = 20, session: Optional[str] = None) -> List[Waypoint]:
        s = session or self.session
        cur = self._conn.execute(
            "SELECT id,session,ts,x,y,yaw,sectors,action,note FROM waypoints"
            " WHERE session=? ORDER BY id DESC LIMIT ?", (s, n))
        return [self._row(r) for r in cur.fetchall()][::-1]

    def all_sessions(self) -> List[Tuple[str, int]]:
        cur = self._conn.execute(
            "SELECT session, COUNT(*) FROM waypoints GROUP BY session ORDER BY MAX(ts) DESC")
        return [(r[0], r[1]) for r in cur.fetchall()]

    def near(self, x: float, y: float, radius: float = 0.5,
             session: Optional[str] = None) -> List[Waypoint]:
        """曾在这个位置附近记录过的路点（跨 session，真正的长期记忆）。"""
        s = session or self.session
        out: List[Waypoint] = []
        for wp in self.history(400, s):
            if wp.x is None or wp.y is None:
                continue
            if math.hypot(wp.x - x, wp.y - y) <= radius:
                out.append(wp)
        return out

    def env_changes(self, session: Optional[str] = None,
                    threshold: float = 0.30) -> List[Dict[str, Any]]:
        """相邻路点雷达对比，找出显著变化。"""
        wps = self.history(200, session)
        changes: List[Dict[str, Any]] = []
        for a, b in zip(wps, wps[1:]):
            if not a.sectors or not b.sectors:
                continue
            diff: Dict[str, Any] = {}
            for k in SECTORS:
                va, vb = a.sectors.get(k), b.sectors.get(k)
                if va is None or vb is None:
                    continue
                if abs(va - vb) > threshold:
                    diff[k] = {"before": va, "after": vb, "delta": round(vb - va, 2)}
            if diff:
                changes.append({"from_id": a.id, "to_id": b.id,
                                "action": b.action, "changes": diff})
        return changes

    def narrowest(self, n: int = 5,
                  session: Optional[str] = None) -> List[Dict[str, Any]]:
        """记录里最窄的几个位置（复盘哪里危险）。"""
        rows: List[Dict[str, Any]] = []
        for wp in self.history(300, session):
            vals = [v for v in wp.sectors.values() if isinstance(v, (int, float))]
            if not vals:
                continue
            rows.append({"id": wp.id, "min_m": round(min(vals), 2),
                         "x": wp.x, "y": wp.y, "action": wp.action})
        return sorted(rows, key=lambda r: r["min_m"])[:n]

    def path_back(self, session: Optional[str] = None) -> List[Dict[str, Any]]:
        """从当前位姿沿历史路点倒序返回的动作序列（局部相对步）。"""
        wps = self.history(60, session)
        if len(wps) < 2:
            return []
        plan: List[Dict[str, Any]] = []
        cur = wps[-1]
        for tgt in reversed(wps[:-1]):
            if None in (cur.x, cur.y, tgt.x, tgt.y):
                continue
            dx, dy = tgt.x - cur.x, tgt.y - cur.y
            dist = math.hypot(dx, dy)
            if dist < 0.05:
                continue
            want = math.atan2(dy, dx)
            turn = want - (cur.yaw or 0.0)
            turn = (turn + math.pi) % (2 * math.pi) - math.pi
            while abs(turn) > 0.8:
                step = 0.8 if turn > 0 else -0.8
                plan.append({"tool": "turn", "args": {"angle_rad": step}})
                turn -= step
            if abs(turn) > 0.06:
                plan.append({"tool": "turn", "args": {"angle_rad": round(turn, 3)}})
            remain = dist
            while remain > 0.28:
                plan.append({"tool": "navigate", "args": {"dx": 0.28, "dy": 0.0}})
                remain -= 0.28
            if remain > 0.06:
                plan.append({"tool": "navigate", "args": {"dx": round(remain, 3), "dy": 0.0}})
            cur = tgt
        if plan:
            plan.append({"tool": "stop", "args": {}})
        return plan

    def summary(self, session: Optional[str] = None) -> Dict[str, Any]:
        """给 LLM 用的一句话摘要。"""
        wps = self.history(200, session)
        sessions = self.all_sessions()
        if not wps:
            return {"total_waypoints": 0, "sessions": len(sessions),
                    "note": "本次尚无记录"}
        xs = [w.x for w in wps if w.x is not None]
        ys = [w.y for w in wps if w.y is not None]
        dist = sum(
            math.hypot(b.x - a.x, b.y - a.y)
            for a, b in zip(wps, wps[1:])
            if None not in (a.x, a.y, b.x, b.y))
        narrow = self.narrowest(2, session)
        return {
            "this_session_waypoints": len(wps),
            "total_sessions": len(sessions),
            "total_db_waypoints": sum(n for _, n in sessions),
            "traveled_m": round(dist, 2),
            "extent_m": ([round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)]
                         if xs and ys else None),
            "env_changes": len(self.env_changes(session)),
            "narrowest": narrow,
            "last": wps[-1].to_dict() if wps else None,
        }

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
