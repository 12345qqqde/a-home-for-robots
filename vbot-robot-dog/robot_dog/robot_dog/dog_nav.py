#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dog_nav.py —— 本地导航层（第②③层）。GPT 只选目标，这里出动作。

分层对照工业界（Nav2 / PX4）：
  ⑤ 任务层  GPT-6-astra：看相机+地图，选一个目标坐标        ~7s / 次，很少调
  ③ 全局规划 OccupancyMap.plan()：A* 在占用栅格上算路径      本地 ~30ms
  ② 局部控制 LocalNav.next_action()：纯追踪 → 离散 RCP 动作  本地 ~1ms
  ① 反射层  dog_patrol.emergency_check()：雷达近了就停       本地

关键：②③① 全在本地，不过云。GPT 只在「目标到达 / 无路可走 / 卡住 /
看到门 / 每 N 步复核」时才被叫醒。这样每步耗时 = RCP 步态时间（2~5s），
而不是 RCP + 7s 网关。

RCP 只接受离散动作（MOVE_FORWARD 0.4m / ROTATE 0.5rad），没有速度接口，
所以这里做的是「把连续路径切成离散动作」，而不是 DWA 那种速度采样。
"""
import math

LOOKAHEAD = 0.75      # 纯追踪前视距离（米）
TURN_TH = 0.30        # 航向误差超过这个值就先转（弧度）
MIN_STEP = 0.12       # 小于这个距离不值得发一条动作
RDP_TOL = 0.12        # 路径简化容差（米）

# ---- 净空驱动（follow-the-gap）：往雷达看得最远的方向走 ----
SELF_RADIUS = 0.45   # 自反射裁剪半径：这一圈是狗自己的壳/腿，不是障碍
GAP_BINS = 72         # 5° 一格
GAP_MAX = 8.0         # 雷达最远有效距离
GAP_SMOOTH = 2        # 最小值滤波半宽（格）：抹掉椅子腿之间的细缝
GAP_CAP = 6.0         # 打分时深度封顶，避免"远处一条走廊"永远压过近处空地


def wrap(a):
    """把角度归一到 (-pi, pi]。"""
    while a > math.pi:
        a -= 2 * math.pi
    while a <= -math.pi:
        a += 2 * math.pi
    return a


def rdp(points, tol=RDP_TOL):
    """Ramer-Douglas-Peucker 折线简化：去掉栅格 A* 的锯齿。"""
    if len(points) < 3:
        return list(points)
    ax, ay = points[0]
    bx, by = points[-1]
    dx, dy = bx - ax, by - ay
    norm = math.hypot(dx, dy)
    worst, idx = -1.0, 0
    for i in range(1, len(points) - 1):
        px, py = points[i]
        if norm < 1e-9:
            d = math.hypot(px - ax, py - ay)
        else:
            d = abs((px - ax) * dy - (py - ay) * dx) / norm
        if d > worst:
            worst, idx = d, i
    if worst <= tol:
        return [points[0], points[-1]]
    left = rdp(points[:idx + 1], tol)
    right = rdp(points[idx:], tol)
    return left[:-1] + right


def clearance_profile(scan, n_bins=GAP_BINS, max_range=GAP_MAX):
    """把雷达点云压成 n_bins 格的「每个方向能看多远」剖面（机器人坐标系）。

    scan 元素兼容 [x,y,dist] 与 collector 的 [x,y,z,dist]；x 前 y 左。
    同一格里取**最近**的点（保守：宁可当它挡着）。

    没点的格子分两种，绝不能一律当成空地：
      · 窄缺口（≤3 格 / 15°）：远处回波稀疏，用左右邻居插值
      · 宽盲区（≥4 格 / 20°）：雷达根本看不见（这台狗背后就有 110° 盲区），
        记 0 = 不可通行。以前一律填 8m，导航就兴冲冲往盲区里撞，
        安全监督器看到 0.2m 又急停，两边永远打架。
    """
    prof = [None] * n_bins
    if not scan:
        return [0.0] * n_bins
    for p in scan:
        try:
            px, py = float(p[0]), float(p[1])
            if len(p) >= 4:
                pz, d = float(p[2]), float(p[3])
                if pz < -0.30 or pz > 0.90:
                    continue
            else:
                d = float(p[2])
        except Exception:
            continue
        if d < SELF_RADIUS or d > max_range:
            continue
        ang = math.atan2(py, px)                       # (-pi, pi]
        b = int((ang + math.pi) / (2 * math.pi) * n_bins) % n_bins
        if prof[b] is None or d < prof[b]:
            prof[b] = d
    return _fill_blind(prof, max_range)


def _fill_blind(prof, max_range, wide=4):
    """把 None（无回波）按缺口宽度区分处理：窄的插值，宽的判不可通行。"""
    n = len(prof)
    if all(v is not None for v in prof):
        return prof
    if all(v is None for v in prof):
        return [0.0] * n
    out = list(prof)
    i = 0
    seen_start = next(k for k in range(n) if prof[k] is not None)
    for step in range(n):
        i = (seen_start + step) % n
        if prof[i] is not None:
            continue
        # 找这段连续缺口的长度和左右邻居
        j = i
        run = 0
        while run < n and prof[(i + run) % n] is None:
            run += 1
        left = prof[(i - 1) % n]
        right = prof[(i + run) % n]
        if run >= wide or left is None or right is None:
            for k in range(run):
                out[(i + k) % n] = 0.0
        else:
            for k in range(run):
                t = (k + 1) / (run + 1)
                out[(i + k) % n] = left * (1 - t) + right * t
    return [max_range if v is None else v for v in out]


def _min_filter_ring(prof, half=GAP_SMOOTH):
    """环形最小值滤波：一个方向只有左右 half 格也都空旷，才算真的能过。
    这是为了不把椅子腿之间 10cm 的缝当成通路。"""
    n = len(prof)
    if half <= 0:
        return list(prof)
    out = []
    for i in range(n):
        v = prof[i]
        for k in range(1, half + 1):
            v = min(v, prof[(i - k) % n], prof[(i + k) % n])
        out.append(v)
    return out


def best_gap(scan, bias_rad=None, bias_weight=0.6, avoid=None,
             n_bins=GAP_BINS, max_range=GAP_MAX):
    """挑「最开阔」的方向 —— 用户要的「往雷达看得更远的空地走」。

    bias_rad：目标方位（机器人坐标系，左正右负）。给了就在深度打分上
              叠加一个朝向目标的偏好，让探索不至于乱走。
    avoid：   最近走过的方位列表，轻微降权，防止在两个方向之间来回摆。
    返回 {"angle","depth","score","profile"}；angle 左正右负。
    """
    prof = clearance_profile(scan, n_bins, max_range)
    smooth = _min_filter_ring(prof)
    best = None
    for i, depth in enumerate(smooth):
        ang = (i + 0.5) / n_bins * 2 * math.pi - math.pi
        score = min(depth, GAP_CAP)
        if bias_rad is not None:
            align = math.cos(wrap(ang - bias_rad))      # 1=正对目标, -1=背对
            score *= (1.0 + bias_weight * align)
        if avoid:
            for a in avoid[-3:]:
                if abs(wrap(ang - a)) < 0.35:
                    score *= 0.55
        if best is None or score > best["score"]:
            best = {"angle": round(ang, 3), "depth": round(depth, 2),
                    "score": round(score, 3)}
    if best is None:
        return {"angle": 0.0, "depth": 0.0, "score": 0.0, "profile": prof}
    best["profile"] = prof
    return best


def gap_action(scan, max_step=0.60, max_turn=0.70, bias_rad=None, avoid=None):
    """净空驱动的一步：先转向最开阔方向，再朝它走。返回动作 dict 或 None。"""
    g = best_gap(scan, bias_rad=bias_rad, avoid=avoid)
    ang, depth = g["angle"], g["depth"]
    if depth < 0.35:
        return None                                     # 四面都堵，交给上层
    if abs(ang) > TURN_TH:
        a = max(-max_turn, min(max_turn, ang))
        return {"action": "turn_left" if a > 0 else "turn_right",
                "angle": round(abs(a), 3),
                "why": "转向最开阔方向 %.0f°（净空 %.2fm）"
                       % (math.degrees(ang), depth),
                "gap": g}
    d = min(max_step, depth - 0.35)
    if d < MIN_STEP:
        return None
    return {"action": "forward", "dist": round(d, 3),
            "why": "朝空地推进（正前净空 %.2fm）" % depth, "gap": g}


class LocalNav:
    """持有一个目标点，把 A* 路径逐拍翻译成 RCP 离散动作。"""

    def __init__(self, om, max_step=0.60, max_turn=0.70):
        self.om = om
        self.max_step = float(max_step)
        self.max_turn = float(max_turn)
        self.goal = None            # (x, y)
        self.goal_src = ""
        self.path = []              # 简化后的世界坐标折线
        self.raw_len = 0
        self.replans = 0
        self.acts = 0               # 本目标下已发出的动作数
        self.best_dist = 1e9
        self.no_gain = 0
        self.blocked = 0
        self._recent_headings = []

    # ---------------- 目标管理 ----------------
    def set_goal(self, x, y, src="gpt"):
        self.goal = (float(x), float(y))
        self.goal_src = src
        self.path = []
        self.acts = 0
        self.best_dist = 1e9
        self.no_gain = 0
        self.blocked = 0

    def clear_goal(self):
        self.goal = None
        self.path = []

    def dist_to_goal(self, pose):
        if not self.goal:
            return 1e9
        return math.hypot(self.goal[0] - pose["x"], self.goal[1] - pose["y"])

    def reached(self, pose, tol=0.45):
        return self.goal is not None and self.dist_to_goal(pose) <= tol

    # ---------------- 规划 ----------------
    def replan(self, pose, inflate=2):
        if not self.goal:
            self.path = []
            return []
        raw = self.om.plan((pose["x"], pose["y"]), self.goal, inflate=inflate)
        self.raw_len = len(raw)
        self.replans += 1
        if not raw:
            self.path = []
            return []
        self.path = rdp([(float(p[0]), float(p[1])) for p in raw])
        return self.path

    def need_replan(self, pose):
        """路径空、或机器人已偏离折线太远，就重算。"""
        if not self.path:
            return True
        return self._off_path(pose) > 0.55

    def _off_path(self, pose):
        px, py = pose["x"], pose["y"]
        best = 1e9
        for i in range(len(self.path) - 1):
            ax, ay = self.path[i]
            bx, by = self.path[i + 1]
            dx, dy = bx - ax, by - ay
            L2 = dx * dx + dy * dy
            if L2 < 1e-9:
                d = math.hypot(px - ax, py - ay)
            else:
                t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
                d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            best = min(best, d)
        if len(self.path) == 1:
            best = math.hypot(px - self.path[0][0], py - self.path[0][1])
        return best

    # ---------------- 出动作 ----------------
    def next_action(self, pose, clearance_front=9.9):
        """返回 {"action","angle"/"dist","why"}；无路可走返回 None。

        clearance_front：正前方净空（米），用来把步长压到安全范围。
        """
        if not self.goal:
            return None
        if self.reached(pose):
            return None
        if self.need_replan(pose):
            self.replan(pose)
        if not self.path:
            return None

        px, py, yaw = pose["x"], pose["y"], pose["yaw"]
        # 沿折线找前视点
        acc = 0.0
        lx, ly = self.path[-1]
        for i in range(len(self.path) - 1):
            ax, ay = self.path[i]
            bx, by = self.path[i + 1]
            seg = math.hypot(bx - ax, by - ay)
            if acc + seg >= LOOKAHEAD:
                t = (LOOKAHEAD - acc) / max(seg, 1e-9)
                lx, ly = ax + t * (bx - ax), ay + t * (by - ay)
                break
            acc += seg
        else:
            lx, ly = self.path[-1]

        want = math.atan2(ly - py, lx - px)
        err = wrap(want - yaw)
        self.acts += 1

        if abs(err) > TURN_TH:
            ang = max(-self.max_turn, min(self.max_turn, err))
            return {"action": "turn_left" if ang > 0 else "turn_right",
                    "angle": round(abs(ang), 3),
                    "why": "对准路径（航向差 %.2frad）" % err}

        d = math.hypot(lx - px, ly - py)
        # 前视点太近但目标还远：折线尾端就在脚下（A* 把目标挪到了近处可通行格），
        # 这时直接朝最后一个路点走，别原地卡死。
        if d < MIN_STEP and self.dist_to_goal(pose) > 0.6 and len(self.path) > 1:
            lx, ly = self.path[-1]
            want = math.atan2(ly - py, lx - px)
            err = wrap(want - yaw)
            if abs(err) > TURN_TH:
                a = max(-self.max_turn, min(self.max_turn, err))
                return {"action": "turn_left" if a > 0 else "turn_right",
                        "angle": round(abs(a), 3), "why": "对准路径末端"}
            d = math.hypot(lx - px, ly - py)
        d = min(d, self.max_step, max(0.0, clearance_front - 0.30))
        if d < MIN_STEP:
            self.blocked += 1
            return None
        self.blocked = 0
        return {"action": "forward", "dist": round(d, 3),
                "why": "沿 A* 路径推进（剩余 %.2fm）" % self.dist_to_goal(pose)}

    def next_action_gap(self, pose, scan, clearance_front=9.9):
        """净空驱动版：朝雷达最开阔的方向走，目标方位只作为偏好权重。

        这是用户要的策略——「往看得更远的空地走」。地图/A* 不可用时的主力。
        """
        bias = None
        if self.goal:
            bias = wrap(math.atan2(self.goal[1] - pose["y"],
                                   self.goal[0] - pose["x"]) - pose["yaw"])
        a = gap_action(scan, max_step=min(self.max_step, max(0.0, clearance_front - 0.30)),
                       max_turn=self.max_turn, bias_rad=bias, avoid=self._recent_headings)
        if a:
            self.acts += 1
            if a["action"] == "forward":
                self._recent_headings.append(pose["yaw"])
                del self._recent_headings[:-4]
        return a

    # ---------------- 卡死判定 ----------------
    def note_progress(self, pose):
        """每个动作后调用。连续 4 个动作没靠近目标 → 判定卡住。"""
        d = self.dist_to_goal(pose)
        if d < self.best_dist - 0.12:
            self.best_dist = d
            self.no_gain = 0
        else:
            self.no_gain += 1
        return self.no_gain >= 4

    # ---------------- 自主选目标（GPT 不可用时的兜底） ----------------
    def frontier_goal(self, pose, frontiers=None):
        """按 团大小/(距离+1) 打分挑一个未探索边界。返回 (x,y,score) 或 None。"""
        fr = frontiers if frontiers is not None else self.om.frontiers()
        best = None
        for f in fr:
            if isinstance(f, dict):
                fx, fy, size = f.get("x", 0), f.get("y", 0), f.get("size", 1)
            else:
                fx, fy = f[0], f[1]
                size = f[2] if len(f) > 2 else 1
            d = math.hypot(fx - pose["x"], fy - pose["y"])
            if d < 0.6:
                continue
            score = size / (d + 1.0)
            if best is None or score > best[2]:
                best = (float(fx), float(fy), round(score, 2))
        return best


# ---------------- 离线自检 ----------------
if __name__ == "__main__":
    import dog_map

    m = dog_map.OccupancyMap(res=0.05, size_m=24.0)
    for yaw in (0.0, math.pi / 2, math.pi):
        for i in range(40):
            x = -6.0 + i * 0.28
            y = -4.0 + 0.6 * math.sin(i * 0.3)
            m.update((x, y, yaw), dog_map._arena_scan(x, y, yaw))
    nav = LocalNav(m, max_step=0.60, max_turn=0.70)
    fr = nav.frontier_goal({"x": -6.0, "y": -4.0})
    print("frontier_goal", fr)
    nav.set_goal(fr[0], fr[1], "frontier")
    pose = {"x": -6.0, "y": -4.0, "yaw": 0.0}
    turns = fwds = 0
    for k in range(60):
        a = nav.next_action(pose, clearance_front=3.0)
        if a is None:
            print("stop at step", k, "dist", round(nav.dist_to_goal(pose), 2))
            break
        if a["action"] == "forward":
            fwds += 1
            pose["x"] += a["dist"] * math.cos(pose["yaw"])
            pose["y"] += a["dist"] * math.sin(pose["yaw"])
        else:
            turns += 1
            sgn = 1 if a["action"] == "turn_left" else -1
            pose["yaw"] = wrap(pose["yaw"] + sgn * a["angle"])
        nav.note_progress(pose)
    print("actions: turns=%d forwards=%d  final=(%.2f, %.2f) dist=%.2f"
          % (turns, fwds, pose["x"], pose["y"], nav.dist_to_goal(pose)))
    print("path nodes raw=%d simplified=%d replans=%d"
          % (nav.raw_len, len(nav.path), nav.replans))

    # ---- 净空驱动自检：同一个合成房间，不用地图不用 A* ----
    print("--- gap mode ---")
    pose = {"x": -6.0, "y": -4.0, "yaw": 0.0}
    nav2 = LocalNav(m, max_step=0.60, max_turn=0.70)
    nav2.set_goal(2.6, 2.0, "door")          # 门洞中心
    t2 = f2 = 0
    moved = 0.0
    for k in range(50):
        scan = dog_map._arena_scan(pose["x"], pose["y"], pose["yaw"])
        a = nav2.next_action_gap(pose, scan)
        if a is None:
            print("gap stop at", k, "dist", round(nav2.dist_to_goal(pose), 2))
            break
        if a["action"] == "forward":
            f2 += 1
            moved += a["dist"]
            pose["x"] += a["dist"] * math.cos(pose["yaw"])
            pose["y"] += a["dist"] * math.sin(pose["yaw"])
        else:
            t2 += 1
            sgn = 1 if a["action"] == "turn_left" else -1
            pose["yaw"] = wrap(pose["yaw"] + sgn * a["angle"])
    print("gap actions: turns=%d forwards=%d travelled=%.2fm final=(%.2f,%.2f) dist_to_door=%.2f"
          % (t2, f2, moved, pose["x"], pose["y"], nav2.dist_to_goal(pose)))
    g = best_gap(dog_map._arena_scan(-6.0, -4.0, 0.0))
    print("best_gap at start: angle=%.0fdeg depth=%.2fm" % (math.degrees(g["angle"]), g["depth"]))