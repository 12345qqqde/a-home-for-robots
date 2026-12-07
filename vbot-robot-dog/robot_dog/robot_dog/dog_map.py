#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dog_map.py —— 机器狗自己的栅格建图 / 长期记忆 / 路径规划引擎。

为什么自己写：这台机器重启后 aorta CLI 的 schema 注册表坏了
（`aorta schema list` = 空，`/slam/set_slam_mode` 直接报 no schema found），
官方的 SLAM 建图服务因此无法启动；但雷达点 + 里程计只要拿得到，
建图本身就是确定性的几何计算，不需要依赖官方服务。

架构对应用户要求的四层：
  1. 感知 → OccupancyMap.update(pose, scan)：射线投射，占用/空闲概率 → 栅格
  2. 实时建模 → to_png()：把栅格画成地图（白=空闲，黑=障碍，灰=未知）
  3. 长期记忆 → save()/load()：栅格 + 已访问格 + 轨迹 落盘，重启不丢
  4. 图上规划 → frontiers() + plan()：找未探索边界，A* 到边界，走一步再重规划

只用 numpy + 标准库，不依赖 PIL / rclpy，笔记本和狗上都能跑。
"""
import json
import math
import os
import struct
import time
import zlib
from collections import deque

import numpy as np

# 概率栅格参数
L_FREE = -0.55      # 一次穿过某格，空闲证据（比占用证据强，人走开要能快速擦掉）
L_OCC = 0.90        # 一次打到某格，占用证据
L_CLAMP = 3.0       # log-odds 截断（原来 5.0，饱和后要 14 次才能擦掉，太黏）
OCC_TH = 0.65       # 判定为障碍的阈值（log-odds）
FREE_TH = -0.35     # 判定为空闲的阈值

# ---- 时间维度：障碍分「静态（墙/家具）」和「动态（人/被挪走的东西）」----
# 没有这一层时，一个人站过 3 秒，他站过的格子就永久是黑的：
# 后来他被别的东西挡住，射线再也穿不过那些格子，空闲证据永远补不上。
STALE_S = 1.0       # 超过这么久没被任何射线碰过 → 认为证据过期
TAU_DYN = 2.5       # 动态障碍的遗忘时间常数（秒）：约 5s 后幽灵障碍消失
TAU_STATIC = 240.0  # 静态障碍几乎不遗忘（墙就是墙）
TAU_FREE = 90.0     # 空闲记忆也会慢慢淡出，逼着重新去看
TAU_VIS = 1.6       # 画面上的淡出速度：动态障碍没被看到就开始变淡，不等阈值
LIVE_S = 0.8        # 超过这么久没有新回波，就不再画"实时点"层
SELF_RADIUS = 0.45  # 这么近的回波是狗自己的壳/腿，不算环境障碍
STATIC_HITS = 10    # 累计被打了这么多次占用……
STATIC_AGE = 8.0    # ……并且跨越这么长时间 → 升级为静态
DECAY_EVERY = 0.4   # 衰减计算的最小间隔（秒），避免每帧都全图扫


class OccupancyMap:
    """以 origin 为中心、边长 size_m、分辨率 res 的栅格地图（世界坐标）。"""

    def __init__(self, res=0.05, size_m=24.0, origin=(0.0, 0.0)):
        self.res = float(res)
        self.size_m = float(size_m)
        self.n = int(round(self.size_m / self.res))
        self.origin = (float(origin[0]), float(origin[1]))
        self.grid = np.zeros((self.n, self.n), dtype=np.float32)  # log-odds
        self.visited = np.zeros((self.n, self.n), dtype=bool)     # 狗实际到过的格
        self.traj = []                                            # [(x,y)]
        # 时间层：每格最后一次被射线碰到的时刻 / 占用次数 / 首次占用时刻 / 是否静态
        self.stamp = np.zeros((self.n, self.n), dtype=np.float64)
        self.hits = np.zeros((self.n, self.n), dtype=np.uint16)
        self.first = np.zeros((self.n, self.n), dtype=np.float64)
        self.static = np.zeros((self.n, self.n), dtype=bool)
        self._last_decay = 0.0
        # 实时层：只保存"最新一帧"的真实回波（世界系），画在记忆图之上。
        # 它不累积——下一帧直接整层替换，所以人走开，点立刻就没了。
        self.live_xy = None
        self.live_t = 0.0
        self.live_xyz = None

    # ---------------- 坐标换算 ----------------
    def w2g(self, x, y):
        gx = int((x - self.origin[0]) / self.res + self.n / 2.0)
        gy = int((y - self.origin[1]) / self.res + self.n / 2.0)
        return gx, gy

    def g2w(self, gx, gy):
        x = (gx - self.n / 2.0) * self.res + self.origin[0]
        y = (gy - self.n / 2.0) * self.res + self.origin[1]
        return x, y

    def inside(self, gx, gy):
        return 0 <= gx < self.n and 0 <= gy < self.n

    # ---------------- 更新 ----------------
    def update(self, pose, scan, max_range=8.0, max_points=900):
        """pose=(x,y,yaw)；scan=[(x,y,dist), ...] 机器人坐标系（x 前 y 左）。"""
        if not pose or scan is None:
            return 0
        if isinstance(pose, dict):
            x = float(pose.get("x") or 0.0)
            y = float(pose.get("y") or 0.0)
            yaw = float(pose.get("yaw") or 0.0)
        else:
            x, y, yaw = float(pose[0]), float(pose[1]), float(pose[2])
        c, s = math.cos(yaw), math.sin(yaw)
        gx0, gy0 = self.w2g(x, y)
        if not self.inside(gx0, gy0):
            return 0
        self.visited[max(0, gy0 - 1):gy0 + 2, max(0, gx0 - 1):gx0 + 2] = True
        if not self.traj or math.hypot(x - self.traj[-1][0], y - self.traj[-1][1]) > 0.05:
            self.traj.append((round(x, 3), round(y, 3)))
            if len(self.traj) > 4000:
                del self.traj[:1000]

        arr = np.asarray(scan, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] == 0:
            return 0
        if arr.shape[1] >= 4:
            z = arr[:, 2]
            dd = arr[:, 3]
            keep = (z >= -0.30) & (z <= 0.90)        # 地面/天花板噪声不进 2D 规划图
        else:
            dd = arr[:, 2]
            keep = np.ones(len(arr), dtype=bool)
        keep &= (dd >= 0.05) & (dd <= max_range)
        arr = arr[keep]
        if len(arr) == 0:
            return 0
        if len(arr) > max_points:
            arr = arr[np.linspace(0, len(arr) - 1, max_points).astype(int)]

        # 世界系 → 栅格系（向量化，不再逐点 Python 循环）
        wx = x + c * arr[:, 0] - s * arr[:, 1]
        wy = y + s * arr[:, 0] + c * arr[:, 1]
        gx1 = ((wx - self.origin[0]) / self.res + self.n / 2.0).astype(np.int32)
        gy1 = ((wy - self.origin[1]) / self.res + self.n / 2.0).astype(np.int32)
        ok = (gx1 >= 0) & (gx1 < self.n) & (gy1 >= 0) & (gy1 < self.n)
        gx1, gy1 = gx1[ok], gy1[ok]
        if len(gx1) == 0:
            return 0

        # 实时层整层替换（去掉打到狗自己身上的回波，否则一圈假障碍）
        lv = np.hypot(arr[:, 0], arr[:, 1])[ok] >= SELF_RADIUS
        self.live_xy = np.stack((wx[ok][lv], wy[ok][lv]), axis=1)
        self.live_t = time.time()
        # 三维层：保留高度，给 3D 点云视图用（2D 规划图仍然只取一个高度切片）
        zz = arr[:, 2] if arr.shape[1] >= 4 else np.zeros(len(arr), dtype=np.float32)
        self.live_xyz = np.stack((wx[ok][lv], wy[ok][lv], zz[ok][lv]), axis=1)

        # 射线投射：一次算完所有射线的沿途格子。
        # 原来用 Python 列表存 (gx,gy) 元组，一帧 14 万个元组、几十 MB，
        # 在内存紧张的机器上直接 MemoryError；现在是两个 int32 矩阵，约 1MB。
        dx = gx1 - gx0
        dy = gy1 - gy0
        steps = np.maximum(np.abs(dx), np.abs(dy))
        maxs = int(steps.max()) if len(steps) else 0
        free_idx = None
        if maxs > 0:
            t = np.arange(maxs, dtype=np.float32)
            frac = t[None, :] / np.maximum(steps[:, None], 1)
            xs = np.rint(gx0 + dx[:, None] * frac).astype(np.int32)
            ys = np.rint(gy0 + dy[:, None] * frac).astype(np.int32)
            valid = t[None, :] < steps[:, None]      # 不含终点（终点是占用）
            fx, fy = xs[valid], ys[valid]
            good = (fx >= 0) & (fx < self.n) & (fy >= 0) & (fy < self.n)
            if good.any():
                free_idx = np.ravel_multi_index((fy[good], fx[good]), self.grid.shape)
        occ_idx = np.ravel_multi_index((gy1, gx1), self.grid.shape)

        now = time.time()
        sflat = self.stamp.ravel()
        if free_idx is not None:
            idx = free_idx
            flat = self.grid.ravel()
            np.add.at(flat, idx, L_FREE)
            np.clip(flat, -L_CLAMP, L_CLAMP, out=flat)
            sflat[idx] = now
            # 被射线穿过 = 这一刻它是空的：动态标记立即失效，静态标记保留
            hflat = self.hits.ravel()
            hflat[idx] = 0
        if len(occ_idx):
            idx = occ_idx
            flat = self.grid.ravel()
            np.add.at(flat, idx, L_OCC)
            np.clip(flat, -L_CLAMP, L_CLAMP, out=flat)
            sflat[idx] = now
            hflat = self.hits.ravel()
            np.add.at(hflat, idx, 1)
            np.minimum(hflat, 60000, out=hflat)
            fflat = self.first.ravel()
            new = fflat[idx] <= 0.0
            if new.any():
                fflat[idx[new]] = now
            # 长期反复被打到 → 升级为静态（墙、桌腿），之后几乎不遗忘
            st = self.static.ravel()
            st[idx] |= (hflat[idx] >= STATIC_HITS) & ((now - fflat[idx]) >= STATIC_AGE)
        return len(arr)

    # ---------------- 时间衰减 ----------------
    def decay(self, now=None):
        """让过期证据自己淡掉。没有这一步，人走开后他站过的格子永远是黑的。

        规则：
          · 占用格超过 STALE_S 没被任何射线碰过 → 按 exp(-age/TAU) 衰减
          · 已确认静态的格用 TAU_STATIC（240s），几乎不动
          · 空闲格用 TAU_FREE（90s）慢慢淡出，逼着重新去看
        返回本次衰减掉的格子数（供监控显示）。
        """
        now = time.time() if now is None else float(now)
        if self._last_decay <= 0.0:
            self._last_decay = now
            return 0
        dt = now - self._last_decay
        if dt < DECAY_EVERY:
            return 0
        self._last_decay = now
        seen = self.stamp > 0.0
        if not seen.any():
            return 0
        age = now - self.stamp
        stale = seen & (age > STALE_S)
        if not stale.any():
            return 0
        occ = stale & (self.grid > 0.0)
        free = stale & (self.grid < 0.0)
        n = int(occ.sum())
        if n:
            # 按「距上次衰减的时间」增量衰减；用全 age 会每次重复扣，几秒就抹平墙
            tau = np.where(self.static, TAU_STATIC, TAU_DYN)
            k = np.exp(-dt / tau).astype(np.float32)
            self.grid[occ] *= k[occ]
            # 淡到阈值以下就把占用计数清掉，避免它一直挂着"静态候选"的身份
            fade = occ & (self.grid < OCC_TH)
            self.hits[fade] = 0
            self.first[fade] = 0.0
            self.static[fade] = False
        if free.any():
            k = math.exp(-dt / TAU_FREE)
            self.grid[free] *= k
        return n

    def dyn_mask(self):
        """当前被判为障碍、但还没确认为静态的格 —— 也就是「可能是人/临时物」。"""
        return (self.grid > OCC_TH) & (~self.static)

    def stats(self):
        occ = self.grid > OCC_TH
        return {"occ_cells": int(occ.sum()),
                "static_cells": int((occ & self.static).sum()),
                "dynamic_cells": int((occ & ~self.static).sum()),
                "free_cells": int((self.grid < FREE_TH).sum())}

    @staticmethod
    def _bresenham(x0, y0, x1, y1):
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        out = []
        n = 0
        while True:
            out.append((x, y))
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
            n += 1
            if n > 600:
                break
        return out

    # ---------------- 图解 ----------------
    def occ_mask(self):
        return self.grid > OCC_TH

    def free_mask(self):
        return self.grid < FREE_TH

    def known(self):
        return np.abs(self.grid) > 1e-6

    def to_rgb(self, now=None):
        """渲染。动态障碍按"多久没被看到"连续变淡——不是攒够阈值才突然消失，
        所以面板上能直接看见人走开后那块橙色在一秒秒退掉。
        最新一帧的真实回波用亮红点叠在最上层，那一层永远只代表"现在"。"""
        now = time.time() if now is None else float(now)
        rgb = np.empty((self.n, self.n, 3), dtype=np.uint8)
        rgb[:] = (110, 110, 110)                      # 未知 = 灰
        free = self.grid < FREE_TH
        occ = self.grid > OCC_TH
        rgb[free] = (245, 245, 245)                   # 空闲 = 白
        rgb[occ] = (25, 25, 30)                       # 静态障碍 = 黑（墙/家具）
        dyn = occ & (~self.static)
        if dyn.any():
            age = np.maximum(0.0, now - self.stamp[dyn])
            k = np.exp(-age / TAU_VIS)[:, None]       # 1=刚看到 → 0=早就没了
            base = np.array([110, 110, 110], dtype=np.float32)
            hot = np.array([255, 120, 20], dtype=np.float32)
            rgb[dyn] = (base + (hot - base) * k).astype(np.uint8)
        if self.live_xy is not None and len(self.live_xy) and (now - self.live_t) <= LIVE_S:
            lx = ((self.live_xy[:, 0] - self.origin[0]) / self.res + self.n / 2.0).astype(np.int32)
            ly = ((self.live_xy[:, 1] - self.origin[1]) / self.res + self.n / 2.0).astype(np.int32)
            m = (lx >= 0) & (lx < self.n) & (ly >= 0) & (ly < self.n)
            rgb[ly[m], lx[m]] = (255, 40, 40)         # 实时回波 = 亮红
        if self.traj:
            for (tx, ty) in self.traj:
                gx, gy = self.w2g(tx, ty)
                if self.inside(gx, gy):
                    rgb[max(0, gy - 1):gy + 2, max(0, gx - 1):gx + 2] = (0, 190, 255)
        return rgb

    def to_png(self, path=None):
        data = self.to_rgb()
        # 交换行序：栅格 y 向上，图像 y 向下
        data = np.flipud(data)
        raw = b"".join(b"\x00" + data[r].tobytes() for r in range(data.shape[0]))
        def chunk(tag, payload):
            return (struct.pack(">I", len(payload)) + tag + payload +
                    struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))
        ihdr = struct.pack(">IIBBBBB", self.n, self.n, 8, 2, 0, 0, 0)
        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
               chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
        if path:
            with open(path, "wb") as f:
                f.write(png)
        return png

    # ---------------- 给 LLM 看的两种表征 ----------------
    def ascii_grid(self, pose, radius_m=9.0, step=0.6, frontiers=None):
        """把机器人周围压成字符网格：. 空闲   # 障碍   ? 未知   @ 自己   * 未探索边界。

        返回 (rows, meta)：rows 从 +y 往下排（北在上），行内从 -x 到 +x（西在左）。
        frontiers 传 [(wx,wy,size)] 或 [{"x":..,"y":..}]，避免每步重跑 BFS。
        """
        px = float(pose.get("x", 0.0))
        py = float(pose.get("y", 0.0))
        n = int(round(2 * radius_m / step)) + 1
        half = n // 2
        frees = []
        for f in (frontiers or []):
            if isinstance(f, dict):
                frees.append((float(f.get("x", 0)), float(f.get("y", 0)), f.get("size", 0)))
            else:
                frees.append((float(f[0]), float(f[1]), f[2] if len(f) > 2 else 0))
        rows = []
        for i in range(n):
            wy = py + (half - i) * step
            line = []
            for j in range(n):
                wx = px + (j - half) * step
                gx, gy = self.w2g(wx, wy)
                if not self.inside(gx, gy):
                    line.append("?")
                    continue
                v = float(self.grid[gy, gx])
                if v > OCC_TH:
                    ch = "#"
                elif v < FREE_TH:
                    ch = "."
                else:
                    ch = "?"
                if ch == "." and any(
                        abs(fx - wx) <= step and abs(fy - wy) <= step for fx, fy, _s in frees):
                    ch = "*"
                line.append(ch)
            rows.append("".join(line))
        # 标记自己（中心格）
        mid = list(rows[half])
        mid[half] = "@"
        rows[half] = "".join(mid)
        return rows, {"step_m": step, "span_m": round(2 * radius_m, 1), "n": n}

    def to_png_focus(self, pose, plan=None, frontier=None, half_m=7.0, scale=2):
        """以机器人为中心裁一块 half_m*2 的方形，放大 scale 倍出 PNG（给视觉模型看）。"""
        rgb = self.to_rgb()
        px = float(pose.get("x", 0.0))
        py = float(pose.get("y", 0.0))
        cx, cy = self.w2g(px, py)
        r = int(half_m / self.res)
        x0, x1 = max(0, cx - r), min(self.n, cx + r)
        y0, y1 = max(0, cy - r), min(self.n, cy + r)
        crop = rgb[y0:y1, x0:x1].copy()
        # 规划路径（蓝）
        if plan:
            for (wx, wy) in plan:
                gx, gy = self.w2g(wx, wy)
                if x0 <= gx < x1 and y0 <= gy < y1:
                    crop[max(0, gy - y0 - 1):gy - y0 + 1,
                         max(0, gx - x0 - 1):gx - x0 + 1] = (0, 120, 255)
        # 未探索边界（紫圈）
        if frontier:
            for f in frontier[:6]:
                fx, fy = float(f[0]), float(f[1])
                gx, gy = self.w2g(fx, fy)
                for k in range(-4, 5):
                    for pt in ((gx + k, gy - 4), (gx + k, gy + 4),
                               (gx - 4, gy + k), (gx + 4, gy + k)):
                        xx, yy = pt
                        if x0 <= xx < x1 and y0 <= yy < y1:
                            crop[yy - y0, xx - x0] = (200, 90, 255)
        # 机器人（红）
        if x0 <= cx < x1 and y0 <= cy < y1:
            crop[max(0, cy - y0 - 3):cy - y0 + 3,
                 max(0, cx - x0 - 3):cx - x0 + 3] = (255, 40, 40)
        data = np.flipud(crop)
        if scale > 1:
            data = np.repeat(np.repeat(data, scale, axis=0), scale, axis=1)
        raw = b"".join(b"\x00" + data[r].tobytes() for r in range(data.shape[0]))
        def chunk(tag, payload):
            return (struct.pack(">I", len(payload)) + tag + payload +
                    struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))
        ihdr = struct.pack(">IIBBBBB", data.shape[1], data.shape[0], 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
                chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))

    # ---------------- 边界（frontier） ----------------
    def frontiers(self, min_cells=8, max_frontiers=12):
        """返回 [(wx, wy, size)]：已知空闲且与未知相邻的格聚成团，取团中心。"""
        free = self.grid < FREE_TH
        unknown = np.abs(self.grid) < 1e-6
        # 未知格膨胀一格
        u = unknown.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                u |= np.roll(np.roll(unknown, dy, 0), dx, 1)
        cand = free & u
        if not cand.any():
            return []
        seen = np.zeros_like(cand)
        out = []
        ys, xs = np.nonzero(cand)
        for y0, x0 in zip(ys, xs):
            if seen[y0, x0]:
                continue
            q = deque([(x0, y0)])
            seen[y0, x0] = True
            cells = []
            while q:
                x, y = q.popleft()
                cells.append((x, y))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if self.inside(nx, ny) and cand[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        q.append((nx, ny))
            if len(cells) >= min_cells:
                cx = sum(c[0] for c in cells) / len(cells)
                cy = sum(c[1] for c in cells) / len(cells)
                wx, wy = self.g2w(cx, cy)
                out.append((round(wx, 3), round(wy, 3), len(cells)))
        out.sort(key=lambda t: -t[2])
        return out[:max_frontiers]

    # ---------------- A* ----------------
    def plan(self, start, goal, inflate=2, max_expand=120000):
        """start/goal 是世界坐标；返回世界坐标路径 [(x,y)...]，失败返回 []。"""
        sx, sy = self.w2g(start[0], start[1])
        gx_, gy_ = self.w2g(goal[0], goal[1])
        if not (self.inside(sx, sy) and self.inside(gx_, gy_)):
            return []
        passable = self.grid < OCC_TH
        if inflate > 0:
            occ = self.grid > OCC_TH
            k = inflate
            grown = occ.copy()
            for dy in range(-k, k + 1):
                for dx in range(-k, k + 1):
                    if dx * dx + dy * dy > k * k:
                        continue
                    grown |= np.roll(np.roll(occ, dy, 0), dx, 1)
            passable = ~grown
        if not passable[gy_, gx_]:
            # 目标被占：在附近找最近的可通行格
            best = None
            for r in range(1, 8):
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        nx, ny = gx_ + dx, gy_ + dy
                        if self.inside(nx, ny) and passable[ny, nx]:
                            d = dx * dx + dy * dy
                            if best is None or d < best[0]:
                                best = (d, nx, ny)
                if best:
                    gx_, gy_ = best[1], best[2]
                    break
            if best is None:
                return []

        n = self.n
        INF = float("inf")
        g = {sx * n + sy: 0.0}
        parent = {}
        def h(x, y):
            dx, dy = abs(x - gx_), abs(y - gy_)
            return (dx + dy) + (1.41421356 - 2) * min(dx, dy)
        open_heap = [(h(sx, sy), 0.0, sx, sy)]
        import heapq
        closed = set()
        goal_key = gx_ * n + gy_
        while open_heap:
            f, gc, x, y = heapq.heappop(open_heap)
            key = x * n + y
            if key in closed:
                continue
            closed.add(key)
            if key == goal_key:
                # 回溯
                path = [(x, y)]
                while key in parent:
                    key = parent[key]
                    px, py = divmod(key, n)
                    path.append((px, py))
                path.reverse()
                return [self.g2w(px, py) for px, py in path]
            if len(closed) > max_expand:
                return []
            for dx, dy, cost in ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                                 (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)):
                nx, ny = x + dx, y + dy
                if not self.inside(nx, ny) or not passable[ny, nx]:
                    continue
                nk = nx * n + ny
                ng = gc + cost
                if ng < g.get(nk, INF):
                    g[nk] = ng
                    parent[nk] = key
                    heapq.heappush(open_heap, (ng + h(nx, ny), ng, nx, ny))
        return []

    # ---------------- 记忆 ----------------
    def save(self, png_path=None, json_path=None, npz_path=None):
        meta = {"res": self.res, "size_m": self.size_m, "n": self.n,
                "origin": list(self.origin), "ts": time.time(),
                "visited_cells": int(self.visited.sum()),
                "known_cells": int(self.known().sum()),
                "occ_cells": int((self.grid > OCC_TH).sum()),
                "free_cells": int((self.grid < FREE_TH).sum()),
                "traj_len": len(self.traj),
                "frontiers": self.frontiers()[:8]}
        if png_path:
            self.to_png(png_path)
            meta["png_mtime"] = os.path.getmtime(png_path)
            meta["png_bytes"] = os.path.getsize(png_path)
        if npz_path:
            np.savez_compressed(npz_path, grid=self.grid, visited=self.visited,
                                traj=np.array(self.traj, dtype=np.float32),
                                stamp=self.stamp, hits=self.hits,
                                first=self.first, static=self.static)
        if json_path:
            with open(json_path, "w") as f:
                json.dump(meta, f, ensure_ascii=False)
        return meta

    def load(self, npz_path):
        try:
            z = np.load(npz_path)
            if z["grid"].shape == self.grid.shape:
                self.grid = z["grid"].astype(np.float32)
                self.visited = z["visited"].astype(bool)
                self.traj = [tuple(map(float, p)) for p in z["traj"]]
                # 时间层一起恢复：静态墙留着，过期的动态障碍下一次 decay 就淡掉
                for k, dt in (("stamp", np.float64), ("hits", np.uint16),
                              ("first", np.float64), ("static", bool)):
                    if k in z and z[k].shape == self.grid.shape:
                        setattr(self, k, z[k].astype(dt))
                self.decay()
                return True
        except Exception:
            pass
        return False


# ---------------- 离线自检：合成一个"房间 + 门 + 走廊" ----------------
def _arena_scan(x, y, yaw, n_rays=240, max_range=8.0):
    """合成环境：20x14 房间，y=7 墙上有门(x∈[2,3.2])，门外一条走廊。"""
    walls = []
    # 外墙
    for t in np.arange(-10, 10, 0.1):
        walls.append((t, -7)); walls.append((t, 7))
    for t in np.arange(-7, 7, 0.1):
        walls.append((-10, t)); walls.append((10, t))
    # 内隔断：中间一道墙，留门洞 x∈[2,3.2] 在 y=2
    for t in np.arange(-10, 10, 0.1):
        if not (2.0 <= t <= 3.2):
            walls.append((t, 2))
    # 几个障碍物
    for i in range(6):
        for j in range(6):
            walls.append((5.0 + i * 0.1, -1.0 + j * 0.1))
    walls = np.array(walls)
    out = []
    c, s = math.cos(yaw), math.sin(yaw)
    for k in range(n_rays):
        ang = -math.pi + 2 * math.pi * k / n_rays
        dx, dy = math.cos(ang), math.sin(ang)
        wx, wy = x + c * dx - s * dy, y + s * dx + c * dy
        best = max_range
        for w in walls:
            vx, vy = w[0] - x, w[1] - y
            proj = vx * wx + vy * wy
            if proj <= 0.05 or proj >= max_range:
                continue
            perp = abs(vx * wy - vy * wx)
            if perp < 0.06 and proj < best:
                best = proj
        out.append((dx * best, dy * best, best))
    return out


if __name__ == "__main__":
    m = OccupancyMap(res=0.05, size_m=24.0)
    # 沿一条 S 形路线扫三圈
    for yaw in (0.0, math.pi / 2, math.pi):
        for i in range(40):
            x = -6.0 + i * 0.28
            y = -4.0 + 0.6 * math.sin(i * 0.3)
            m.update((x, y, yaw), _arena_scan(x, y, yaw))
    fr = m.frontiers()
    print("known", int(m.known().sum()), "occ", int((m.grid > OCC_TH).sum()),
          "free", int((m.grid < FREE_TH).sum()))
    print("frontiers", fr[:5])
    if fr:
        path = m.plan((-6.0, -4.0), (fr[0][0], fr[0][1]))
        print("plan_len", len(path), "end", path[-1] if path else None)
    os.makedirs("/tmp", exist_ok=True)
    meta = m.save("/tmp/test_map.png", "/tmp/test_map.json", "/tmp/test_map.npz")
    print("saved", meta["png_bytes"], "bytes; visited", meta["visited_cells"])
    m2 = OccupancyMap(res=0.05, size_m=24.0)
    print("reload ok:", m2.load("/tmp/test_map.npz"), int(m2.known().sum()))
