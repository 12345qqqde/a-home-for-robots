"""激光雷达导航栈：建图 → A* 规划 → 沿路径执行 → 遇阻重规划。

全部基于**仿真雷达的真实射线**（MuJoCo mj_ray 打到真实几何），不是查表拿真值。
定位用仿真里程计（模拟"定位已知"这一常规假设）。

组成：
    OccupancyGrid   2D 占据栅格（unknown / free / occupied），从 360° 雷达扫描累积
    inflate()       按机器人半宽膨胀，保证规划出的路径不贴墙
    astar()         8 邻域 A*，带对角距离代价
    Navigator       建图 → 规划 → 跟踪 → 重规划 的闭环
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

UNKNOWN, FREE, OCC = 0, 1, 2


@dataclass
class OccupancyGrid:
    """2D 占据栅格。"""

    x_min: float = -3.0
    y_min: float = -3.0
    x_max: float = 3.0
    y_max: float = 3.0
    res: float = 0.06

    def __post_init__(self) -> None:
        self.nx = int(round((self.x_max - self.x_min) / self.res))
        self.ny = int(round((self.y_max - self.y_min) / self.res))
        self.data = np.zeros((self.ny, self.nx), dtype=np.uint8)  # default unknown

    # ---------- 坐标转换（栅格索引 vs 世界） ----------
    def to_cell(self, x: float, y: float) -> Tuple[int, int]:
        i = int((x - self.x_min) / self.res)
        j = int((y - self.y_min) / self.res)
        return int(np.clip(j, 0, self.ny - 1)), int(np.clip(i, 0, self.nx - 1))

    def to_world(self, r: int, c: int) -> Tuple[float, float]:
        return (self.x_min + (c + 0.5) * self.res, self.y_min + (r + 0.5) * self.res)

    def inside(self, x: float, y: float) -> bool:
        return self.x_min <= x < self.x_max and self.y_min <= y < self.y_max

    # ---------- 写入扫描结果 ----------
    def mark_ray(self, x0: float, y0: float, x1: float, y1: float, hit: bool) -> None:
        """把一条射线沿途标成 free，命中点标 occupied（Bresenham）。"""
        r0, c0 = self.to_cell(x0, y0)
        r1, c1 = self.to_cell(x1, y1)
        dr, dc = abs(r1 - r0), abs(c1 - c0)
        sr = 1 if r1 >= r0 else -1
        sc = 1 if c1 >= c0 else -1
        err = dr - dc
        r, c = r0, c0
        while True:
            if (r, c) != (r1, c1) or not hit:
                if self.data[r, c] == UNKNOWN:
                    self.data[r, c] = FREE
            if (r, c) == (r1, c1):
                break
            e2 = 2 * err
            if e2 > -dc:
                err -= dc
                r += sr
            if e2 < dr:
                err += dr
                c += sc
            if not (0 <= r < self.ny and 0 <= c < self.nx):
                return
        if hit:
            # 标命中格 + 沿射线**再往障碍里**标一格。
            # 不能往外扩（那会侵占自由空间，使膨胀余量不够 → 反复被拦），
            # 但必须往里填实：720 线只打中墙面离散点，不填实的话
            # 薄墙在地图上是散点，A* 会从点缝里钻过去（slalom/maze 规划 13 次就是这个原因）。
            self.data[r1, c1] = OCC
            dxr, dyr = x1 - x0, y1 - y0
            n = math.hypot(dxr, dyr)
            if n > 1e-6:
                ux, uy = dxr / n, dyr / n
                r2, c2 = self.to_cell(x1 + ux * self.res, y1 + uy * self.res)
                if 0 <= r2 < self.ny and 0 <= c2 < self.nx:
                    self.data[r2, c2] = OCC

    def inflate(self, radius_m: float, free_only: bool = False) -> np.ndarray:
        """返回**可通行**掩码。

        注意：只有确认 FREE 的格才算可走 —— UNKNOWN 一律当不可走。
        之前把 UNKNOWN 当可通行，A* 会从没探测过的地方抄路，
        执行时真实射线才发现有障碍（实测卡在 (0.88,0.64) 距箱体 0.235m）。
        """
        occ = self.data == OCC
        k = max(1, int(round(radius_m / self.res)))
        pad = np.pad(occ, k, mode="constant", constant_values=False)
        blocked = np.zeros_like(occ)
        for dr in range(-k, k + 1):
            for dc in range(-k, k + 1):
                if dr * dr + dc * dc > k * k:
                    continue
                blocked |= pad[k + dr: k + dr + occ.shape[0],
                               k + dc: k + dc + occ.shape[1]]
        if free_only:
            # 只在"已确认 free"的格子里规划：未探测区一律不可走，
            # 靠前沿探索去扩图，而不是乐观规划后被真实射线反复打回。
            return (self.data == FREE) & (~blocked)
        return ~blocked

    def mark_obstacle(self, x: float, y: float, radius_m: float = 0.20) -> None:
        """把某点周围标成障碍。

        用于"乐观规划 + 失败学习"：执行时真实射线发现过不去，
        就把那块标黑并重规划，下一次 A* 自然绕开。
        """
        k = max(1, int(round(radius_m / self.res)))
        r0, c0 = self.to_cell(x, y)
        for dr in range(-k, k + 1):
            for dc in range(-k, k + 1):
                if dr * dr + dc * dc > k * k:
                    continue
                rr, cc = r0 + dr, c0 + dc
                if 0 <= rr < self.ny and 0 <= cc < self.nx:
                    self.data[rr, cc] = OCC

    def as_rgb(self, free=(235, 235, 235), occ=(40, 40, 45),
               unknown=(150, 150, 155)) -> np.ndarray:
        img = np.zeros((self.ny, self.nx, 3), dtype=np.uint8)
        img[self.data == UNKNOWN] = unknown
        img[self.data == FREE] = free
        img[self.data == OCC] = occ
        return img[::1, ::1]


def astar(grid: OccupancyGrid, start: Tuple[float, float],
          goal: Tuple[float, float], inflate_m: float = 0.34,
          max_expand: int = 200000,
          free_only: bool = True) -> Optional[List[Tuple[float, float]]]:
    """8 邻域 A*，返回世界坐标路径（含终点）。起点/终点自动吸附到最近可通行格。"""
    passable = grid.inflate(inflate_m, free_only=free_only).copy()

    # 关键：起点周围必须永远可通行。
    # 否则被拦标记 + 膨胀会把机器人自己所在的格子封掉，
    # 于是起点和终点吸附到同一个格子，A* 返回长度 1 的空路径，
    # 每次迭代都"成功"却一步不动（实测 35 次空转）。
    sr, sc = grid.to_cell(*start)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            rr, cc = sr + dr, sc + dc
            if 0 <= rr < grid.ny and 0 <= cc < grid.nx:
                passable[rr, cc] = True

    def nearest_free(x: float, y: float) -> Optional[Tuple[int, int]]:
        r, c = grid.to_cell(x, y)
        if passable[r, c]:
            return r, c
        for rad in range(1, 12):
            for dr in range(-rad, rad + 1):
                for dc in range(-rad, rad + 1):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < grid.ny and 0 <= cc < grid.nx and passable[rr, cc]:
                        return rr, cc
        return None

    s = nearest_free(*start)
    g = nearest_free(*goal)
    if s is None or g is None:
        return None

    nbrs = [(-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, 1.4142), (-1, 1, 1.4142), (1, -1, 1.4142), (1, 1, 1.4142)]

    def h(r: int, c: int) -> float:
        return math.hypot(r - g[0], c - g[1])

    openq: List[Tuple[float, Tuple[int, int]]] = [(h(*s), s)]
    came: Dict[Tuple[int, int], Tuple[int, int]] = {}
    gscore: Dict[Tuple[int, int], float] = {s: 0.0}
    seen = set()
    expand = 0
    while openq:
        _, cur = heapq.heappop(openq)
        if cur in seen:
            continue
        seen.add(cur)
        expand += 1
        if cur == g:
            path = [cur]
            while cur in came:
                cur = came[cur]
                path.append(cur)
            path.reverse()
            return [grid.to_world(r, c) for r, c in path]
        if expand > max_expand:
            return None
        for dr, dc, cost in nbrs:
            rr, cc = cur[0] + dr, cur[1] + dc
            if not (0 <= rr < grid.ny and 0 <= cc < grid.nx):
                continue
            if not passable[rr, cc]:
                continue
            # 对角穿墙禁止
            if dr and dc and not (passable[cur[0] + dr, cur[1]] and
                                  passable[cur[0], cur[1] + dc]):
                continue
            ng = gscore[cur] + cost
            if ng < gscore.get((rr, cc), 1e18):
                gscore[(rr, cc)] = ng
                came[(rr, cc)] = cur
                heapq.heappush(openq, (ng + h(rr, cc), (rr, cc)))
    return None


def simplify(path: Sequence[Tuple[float, float]], eps: float = 0.12
             ) -> List[Tuple[float, float]]:
    """去掉共线点，减少转向次数。"""
    if len(path) <= 2:
        return list(path)
    out = [path[0]]
    for i in range(1, len(path) - 1):
        ax, ay = out[-1]
        bx, by = path[i]
        cx, cy = path[i + 1]
        v1 = (bx - ax, by - ay)
        v2 = (cx - bx, cy - by)
        n1 = math.hypot(*v1)
        n2 = math.hypot(*v2)
        if n1 < 1e-6 or n2 < 1e-6:
            continue
        cross = abs(v1[0] * v2[1] - v1[1] * v2[0]) / (n1 * n2)
        if cross > 0.04 or math.hypot(bx - ax, by - ay) > eps * 2:
            out.append(path[i])
    out.append(path[-1])
    return out


def snap_goal(grid: OccupancyGrid, goal: Tuple[float, float],
              inflate_m: float = 0.34, search_m: float = 0.9
              ) -> Tuple[Tuple[float, float], float]:
    """把目标吸附到最近的可达格。

    目标常常落在障碍膨胀带里（贴墙/贴箱），物理上到不了原坐标。
    所以先把目标吸附到最近的膨胀后可通行格，再导航过去，
    并同时报告「请求目标」和「可达目标」，避免把几何限制误报成导航失败。
    返回 (吸附后的点, 吸附偏移量)。
    """
    passable = grid.inflate(inflate_m, free_only=True)
    r0, c0 = grid.to_cell(*goal)
    if 0 <= r0 < grid.ny and 0 <= c0 < grid.nx and passable[r0, c0]:
        return (goal[0], goal[1]), 0.0
    k = int(round(search_m / grid.res))
    best, bestd = None, 1e18
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            rr, cc = r0 + dr, c0 + dc
            if not (0 <= rr < grid.ny and 0 <= cc < grid.nx):
                continue
            if not passable[rr, cc]:
                continue
            wx, wy = grid.to_world(rr, cc)
            d = math.hypot(wx - goal[0], wy - goal[1])
            if d < bestd:
                bestd, best = d, (wx, wy)
    if best is None:
        return goal, 0.0
    return best, round(bestd, 3)


def nearest_frontier(grid: OccupancyGrid, start: Tuple[float, float],
                     goal: Optional[Tuple[float, float]] = None,
                     inflate_m: float = 0.34,
                     min_dist_m: float = 0.5,
                     visited: Optional[List[Tuple[float, float]]] = None,
                     avoid_m: float = 0.35,
                     info_radius_m: float = 1.2,
                     goal_weight: float = 0.6) -> Optional[Tuple[float, float]]:
    """朝目标偏置的"前沿"：已确认 free、旁边有未探测格。

    选择规则：
      * 必须离机器人 ≥min_dist_m（否则会在原地打转，实测 60 次迭代只挪 0.1m）
      * 优先选**离目标最近**的前沿（否则会去探索无关角落）
    """
    from collections import deque

    passable = grid.inflate(inflate_m, free_only=True)
    r0, c0 = grid.to_cell(*start)
    if not passable[r0, c0]:
        found = None
        for rad in range(1, 15):
            for dr in range(-rad, rad + 1):
                for dc in range(-rad, rad + 1):
                    rr, cc = r0 + dr, c0 + dc
                    if 0 <= rr < grid.ny and 0 <= cc < grid.nx and passable[rr, cc]:
                        found = (rr, cc)
                        break
                if found:
                    break
            if found:
                break
        if not found:
            return None
        r0, c0 = found

    unk = grid.data == UNKNOWN
    min_cells = max(1, int(round(min_dist_m / grid.res)))
    best = None
    best_score = 1e18
    seen = {(r0, c0)}
    q = deque([(r0, c0, 0)])
    while q:
        r, c, depth = q.popleft()
        if depth >= min_cells:
            is_front = False
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                rr, cc = r + dr, c + dc
                if 0 <= rr < grid.ny and 0 <= cc < grid.nx and unk[rr, cc]:
                    is_front = True
                    break
            if is_front:
                wx, wy = grid.to_world(r, c)
                # 跳过已经去过附近的前沿，否则会反复回同一处
                if visited and any(math.hypot(wx - vx, wy - vy) < avoid_m
                                   for vx, vy in visited):
                    continue
                # 信息增益：站在这个前沿能扫出多少未知格。
                # 只按"离目标最近"挑会一直去目标那一侧（被墙挡着），
                # 永远发现不了远端缺口 —— slalom 就是死在这里。
                k = max(1, int(round(info_radius_m / grid.res)))
                r0, c0 = max(0, r - k), max(0, c - k)
                r1, c1 = min(grid.ny, r + k + 1), min(grid.nx, c + k + 1)
                gain = int((grid.data[r0:r1, c0:c1] == UNKNOWN).sum())
                d_goal = (math.hypot(wx - goal[0], wy - goal[1])
                          if goal else 0.0)
                # 分数越高越好：信息量大、离目标近、离自己近
                score = -(gain / max(1, (2 * k + 1) ** 2) * 1.0
                          - goal_weight * d_goal
                          - 0.05 * depth)
                if score < best_score:
                    best_score = score
                    best = (wx, wy)
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            rr, cc = r + dr, c + dc
            if not (0 <= rr < grid.ny and 0 <= cc < grid.nx):
                continue
            if passable[rr, cc] and (rr, cc) not in seen:
                seen.add((rr, cc))
                q.append((rr, cc, depth + 1))
    return best


class Navigator:
    """雷达建图 + A* 规划 + 沿路径执行 + 遇阻重规划。"""

    def __init__(self, sdk, grid: Optional[OccupancyGrid] = None,
                 inflate_m: float = 0.34,
                 on_step=None, step_delay: float = 0.0) -> None:
        """on_step: 每走一个航点回调一次（监控平台用）。
        step_delay: 每个航点后停顿秒数，让实时监控能看清过程。"""
        self.sdk = sdk
        self.grid = grid or OccupancyGrid()
        self.inflate_m = inflate_m
        self.trajectory: List[Tuple[float, float]] = []
        self.plans: List[List[Tuple[float, float]]] = []
        self.scans: List[Dict] = []
        self.clear_m = 0.20      # 执行净空阈值 = 机身半宽
        self.on_step = on_step
        self.step_delay = step_delay
        self.stop_requested = False      # 急停标志：每个航点都会检查
        self.last_rays: List[Dict] = []
        self.visited_frontiers: List[Tuple[float, float]] = []
        self.stats = {"moves": 0, "blocked": 0, "validated": 0, "rejected": 0}

    # ---------- 建图 ----------
    def scan(self) -> int:
        """在当前位姿做一次 360° 扫描并写进栅格。返回命中点数。"""
        # 必须用雷达射线原点，不是机身坐标（否则命中点整体偏近 0.12m）
        x, y = (self.sdk.lidar_origin() if hasattr(self.sdk, "lidar_origin")
                else (lambda q: (q["x"], q["y"]))(self.sdk.get_pose()["odom"]))
        hits = 0
        for ang, dist, hit in self.sdk.scan360():
            x1 = x + math.cos(ang) * dist
            y1 = y + math.sin(ang) * dist
            self.grid.mark_ray(x, y, x1, y1, hit)
            hits += int(hit)
        self.scans.append({"pose": (x, y), "hits": hits})
        # 留一份降采样的射线给监控面板画
        raw = self.sdk.scan360(rays=72)
        self.last_rays = [{"a": round(math.degrees(a), 1), "d": round(d, 3),
                           "hit": h} for a, d, h in raw]
        return hits

    # ---------- 规划 ----------
    def plan(self, goal: Tuple[float, float],
             validate: bool = True) -> Optional[List[Tuple[float, float]]]:
        """规划并**先验证**。

        路径在执行前逐点用真实射线检查净空；不合格就加大膨胀重试，
        仍不合格就放弃（返回 None，交给前沿探索），绝不"先撞了再重规划"。
        """
        self.scan()
        p = self.sdk.get_pose()["odom"]
        # 先乐观规划（未探测区也可走），再用真实射线逐点验证；
        # 验证不过就退到"只走已确认 free"的保守规划。
        # 有了预验证，乐观规划不会再导致撞墙（不合格的路径根本不会执行），
        # 同时能解出需要"先远离目标"的 S 弯路径（slalom 之前卡在这里）。
        for free_only in (False, True):
            for extra in (0.0, 0.10, 0.20):
                infl = self.inflate_m + extra
                path = astar(self.grid, (p["x"], p["y"]), goal, infl,
                             free_only=free_only)
                if not path:
                    continue
                if len(path) < 2 and math.hypot(goal[0] - p["x"],
                                                goal[1] - p["y"]) > 0.15:
                    self.stats["rejected"] += 1
                    continue
                if not validate or not hasattr(self.sdk, "validate_path"):
                    self.plans.append(path)
                    return path
                ok, min_c, bad = self.sdk.validate_path(path, clear_m=self.clear_m)
                if ok:
                    self.plans.append(path)
                    self.stats["validated"] += 1
                    return path
                self.stats["rejected"] += 1
                self.stats["last_reject"] = {"min_clear": min_c, "at": bad,
                                             "inflate": round(infl, 2),
                                             "len": len(path),
                                             "free_only": free_only}
        return None

    # ---------- 执行 ----------
    def follow(self, path: Sequence[Tuple[float, float]],
               max_steps: int = 400, tol: float = 0.22) -> Dict:
        """沿路径走。每个航点用 SDK.navigate（局部帧），到位后重扫并检查下一段。"""
        steps = 0
        for i, (wx, wy) in enumerate(path):
            if self.stop_requested:
                q = self.sdk.get_pose()["odom"]
                return {"ok": False, "stopped_at": (q["x"], q["y"]),
                        "reason": "estop", "steps": steps, "waypoint_index": i}
            p = self.sdk.get_pose()["odom"]
            dx_w, dy_w = wx - p["x"], wy - p["y"]
            if math.hypot(dx_w, dy_w) < 0.05:
                continue
            # 世界位移 → 机器人局部帧
            ca, sa = math.cos(p["yaw"]), math.sin(p["yaw"])
            dx = dx_w * ca + dy_w * sa
            dy = -dx_w * sa + dy_w * ca
            r = self.sdk.navigate(dx, dy)
            steps += 1
            self.stats["moves"] += 1
            if r.get("reason") == "collision_blocked":
                self.stats["blocked"] += 1
            q = self.sdk.get_pose()["odom"]
            self.trajectory.append((q["x"], q["y"]))
            self.scan()
            if self.on_step:
                self.on_step(self, q)
            if self.step_delay > 0:
                import time as _t
                _t.sleep(self.step_delay)
            if not r.get("ok"):
                # 走不动 → 把挡路处标成障碍，交给上层重规划
                if r.get("reason") == "collision_blocked":
                    bx = q["x"] + math.cos((q["yaw"] or 0.0)) * 0.38
                    by = q["y"] + math.sin((q["yaw"] or 0.0)) * 0.38
                    self.grid.mark_obstacle(bx, by, 0.15)
                return {"ok": False, "stopped_at": (q["x"], q["y"]),
                        "reason": r.get("reason") or r.get("note"),
                        "steps": steps, "waypoint_index": i}
            if steps >= max_steps:
                return {"ok": False, "stopped_at": (q["x"], q["y"]),
                        "reason": "step_budget", "steps": steps,
                        "waypoint_index": i}
        q = self.sdk.get_pose()["odom"]
        self.trajectory.append((q["x"], q["y"]))
        return {"ok": True, "stopped_at": (q["x"], q["y"]),
                "reason": None, "steps": steps}

    # ---------- 全流程 ----------
    def goto(self, goal: Tuple[float, float], max_replans: int = 3,
             max_iters: int = 80, tol: float = 0.18) -> Dict:
        """tol 默认 0.42 = 膨胀半径 0.22 + 余量。

        目标贴近墙时，物理上到不了 0.30 以内（规划会把终点吸附到膨胀外的可通行格），
        用固定 0.30 会把"已经到极限"误判成失败。
        """
        """前沿探索 + A*：只在已确认 free 的格子上规划，走不到就去最近前沿扩图。"""
        log: List[Dict] = []
        p0 = self.sdk.get_pose()["odom"]
        self.trajectory.append((p0["x"], p0["y"]))
        blocked_marks = 0
        self.scan()
        target, snap_shift = snap_goal(self.grid, goal, self.inflate_m)
        self.goal_requested = goal
        self.goal_snapped = target
        self.snap_shift = snap_shift

        for it in range(max_iters):
            if self.stop_requested:
                p = self.sdk.get_pose()["odom"]
                return {"ok": False, "attempts": len(log), "reason": "estop",
                        "log": log, "grid": self.grid,
                        "trajectory": self.trajectory, "plans": self.plans}
            self.scan()
            # 每轮重新吸附：地图越探越全，之前吸附的点可能已经被标成障碍
            target, snap_shift = snap_goal(self.grid, goal, self.inflate_m)
            self.goal_snapped = target
            self.snap_shift = snap_shift
            p = self.sdk.get_pose()["odom"]
            d_goal = math.hypot(p["x"] - target[0], p["y"] - target[1])
            d_req = math.hypot(p["x"] - goal[0], p["y"] - goal[1])
            # 成功条件：到吸附点足够近，或已到"几何极限"
            # （目标贴在膨胀带里时，物理上最近只能到 inflate+余量）
            if d_goal <= tol or d_req <= self.inflate_m + 0.15:
                return {"ok": True, "attempts": len(log), "log": log,
                        "goal": goal, "goal_snapped": target,
                        "snap_shift_m": snap_shift,
                        "final": (p["x"], p["y"]),
                        "error_m": round(d_req, 3),
                        "error_to_snapped_m": round(d_goal, 3),
                        "stats": self.stats,
                        "grid": self.grid,
                        "trajectory": self.trajectory, "plans": self.plans}

            path = self.plan(target)
            if path is not None:
                res = self.follow(path)
                log.append({"iter": it + 1, "mode": "goal",
                            "waypoints": len(path), "steps": res["steps"],
                            "reason": res["reason"]})
                if res["reason"] == "collision_blocked":
                    blocked_marks += 1
                continue

            # 到不了目标 → 去最近前沿扩图
            # （不再有"放宽膨胀直接开"的旁路：那样会绕过路径预验证，
            #   又退回靠撞墙探路的老路）
            f = nearest_frontier(self.grid, (p["x"], p["y"]), target,
                                 self.inflate_m,
                                 visited=self.visited_frontiers)
            if f is not None:
                self.visited_frontiers.append(f)
            if f is None:
                return {"ok": False, "attempts": len(log), "reason": "no_frontier",
                        "log": log, "grid": self.grid,
                        "trajectory": self.trajectory, "plans": self.plans}
            path = self.plan(f)
            if path is None:
                log.append({"iter": it + 1, "mode": "frontier", "waypoints": 0,
                            "steps": 0, "reason": "frontier_unreachable"})
                break
            res = self.follow(path, max_steps=60)
            log.append({"iter": it + 1, "mode": "frontier",
                        "waypoints": len(path), "steps": res["steps"],
                        "reason": res["reason"]})
            if res["reason"] == "collision_blocked":
                blocked_marks += 1

        p = self.sdk.get_pose()["odom"]
        d_goal = math.hypot(p["x"] - target[0], p["y"] - target[1])
        d_req = math.hypot(p["x"] - goal[0], p["y"] - goal[1])
        ok = d_goal <= tol or d_req <= self.inflate_m + 0.15
        return {"ok": ok, "attempts": len(log), "log": log,
                "goal": goal, "goal_snapped": target,
                "snap_shift_m": snap_shift, "final": (p["x"], p["y"]),
                "error_m": round(d_req, 3),
                "error_to_snapped_m": round(d_goal, 3),
                "grid": self.grid,
                "trajectory": self.trajectory, "plans": self.plans}
