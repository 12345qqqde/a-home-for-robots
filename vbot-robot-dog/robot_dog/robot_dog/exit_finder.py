"""门洞 / 出口检测 —— 从激光雷达累积的占据栅格里找墙上的缺口。

思路（不依赖 VLM，纯几何，最稳）：
    门 = 两段墙之间的缺口，宽度通常 0.8~2.2m，且缺口后方是可通行的空地。

算法：
    1. 把雷达点累积到世界坐标系的占据栅格（只取机身高度层）
    2. 膨胀一圈，去掉零星噪点
    3. 对每个角度做径向扫描：沿射线方向找"被占据 → 空闲 → 被占据"的模式
       其中空闲段长度在门宽范围内 → 候选门洞
    4. 候选门洞要满足：两侧都有墙（不是空旷处的孤立空隙）、
       缺口中心前方有可通行空间（能走过去）
    5. 聚类去重，输出候选门（位置、朝向、宽度、置信度）

返回的候选门按"距离近 + 宽度合适 + 置信度高"排序。
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import numpy as np


class OccupancyAccum:
    """世界坐标占据栅格（累积多帧雷达点）。"""

    def __init__(self, res: float = 0.10, half: float = 15.0) -> None:
        self.res = res
        self.half = half
        self.n = int(2 * half / res)
        self.occ = np.zeros((self.n, self.n), dtype=np.uint8)
        self.count = 0

    def to_cell(self, x: float, y: float) -> Tuple[int, int]:
        return (int((x + self.half) / self.res), int((y + self.half) / self.res))

    def add_points(self, pts: np.ndarray, z_lo: float = -0.15, z_hi: float = 0.60) -> int:
        """pts: Nx3 或 Nx4（x,y,z[,d]）。返回新增占据格数。"""
        if pts is None or len(pts) == 0:
            return 0
        p = np.asarray(pts, dtype=np.float64)
        if p.shape[1] < 3:
            return 0
        m = (p[:, 2] >= z_lo) & (p[:, 2] <= z_hi)
        p = p[m]
        if len(p) == 0:
            return 0
        cx = ((p[:, 0] + self.half) / self.res).astype(int)
        cy = ((p[:, 1] + self.half) / self.res).astype(int)
        ok = (cx >= 0) & (cx < self.n) & (cy >= 0) & (cy < self.n)
        before = int(self.occ.sum())
        self.occ[cy[ok], cx[ok]] = 1
        self.count += int(ok.sum())
        return int(self.occ.sum()) - before

    def world(self, cx: int, cy: int) -> Tuple[float, float]:
        return ((cx + 0.5) * self.res - self.half, (cy + 0.5) * self.res - self.half)


def _dilate(a: np.ndarray, r: int = 1) -> np.ndarray:
    out = a.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx == 0 and dy == 0:
                continue
            sh = np.roll(np.roll(a, dy, axis=0), dx, axis=1)
            out |= sh
    return out


def find_doors(acc: OccupancyAccum, robot_xy: Tuple[float, float],
               robot_yaw: float, min_w: float = 0.75, max_w: float = 2.4,
               max_range: float = 8.0, n_rays: int = 720,
               jump: float = 0.45, debug: bool = False) -> List[Dict]:
    """在栅格里找候选门洞（测距突变法）。

    原理：门是墙上的缺口。沿墙的方向看，门的那些射线"首达距离"会突然
    比两侧的墙远很多——这就是测距突变。缺口宽度 = 突变角度区间 × 墙距离。

    之前用"径向扫 occupied→free→occupied"是错的：那样找到的是门后的走廊，
    不是门本身（离线测试误差 1.43m）。
    """
    occ = _dilate(acc.occ, 1)      # 膨胀图：只用于射线扫描抗噪
    raw = acc.occ                 # 未膨胀图：用于测门宽（膨胀会让墙变厚、门洞被压缩 0.2m）
    rx, ry = robot_xy
    res = acc.res

    # 1. 每条射线的首达距离
    first = np.full(n_rays, max_range, dtype=np.float64)
    for i in range(n_rays):
        ang = robot_yaw + 2 * math.pi * i / n_rays
        dx, dy = math.cos(ang), math.sin(ang)
        for s in np.arange(0.25, max_range, res * 0.5):
            cx, cy = acc.to_cell(rx + dx * s, ry + dy * s)
            if not (0 <= cx < acc.n and 0 <= cy < acc.n):
                break
            if occ[cy, cx]:
                first[i] = s
                break

    # 2. 找突变：比"墙面基准距离"远 jump 以上的射线
    #    基准用窗口内**最小值**——中值会把门射线自己算进去（门宽可能占满窗口），
    #    最小值能保证窗口里只要有一条墙射线，基准就是墙
    W = max(24, n_rays // 18)
    wall_d = np.empty(n_rays)
    for i in range(n_rays):
        wall_d[i] = float(min(first[(i + k) % n_rays] for k in range(-W, W + 1, 2)))
    is_gap = (first - wall_d) > jump

    # 3. 连续缺口分组 → 门
    #    必须从"非缺口"的位置开始环形遍历：门可能跨 0°/360° 边界
    #    （实测门在正前方时会被劈成 712..720 和 0..11 两段，两侧墙距取错）
    cands: List[Dict] = []
    start = 0
    while start < n_rays and is_gap[start]:
        start += 1
    if start >= n_rays:
        return []
    seen = set()          # 不加这个会把同一扇门按每个起点重复处理一遍
    for off in range(n_rays):
        i = (start + off) % n_rays
        if not is_gap[i] or i in seen:
            continue
        span = 0
        while span < n_rays and is_gap[(i + span) % n_rays]:
            seen.add((i + span) % n_rays)
            span += 1
        j = (i + span) % n_rays
        if span < 3:
            continue
        # 两侧墙距要接近——真门开在同一直墙上；
        # 墙角是两面墙交汇，两侧距离差很大，直接排除（这是之前的误报来源）
        s1, s2 = wall_d[(i - 1) % n_rays], wall_d[j % n_rays]
        if debug:
            print(f"[段 起={i}({i*360/n_rays:.1f}°) 跨度={span}] s1={s1:.2f} s2={s2:.2f}")
        if abs(s1 - s2) > 0.5:
            if debug: print("   拒绝：两侧墙距差 > 0.5（墙角）")
            continue
        wd = float((s1 + s2) / 2.0)
        if wd >= max_range - 0.5:
            if debug: print("   拒绝：墙距超出量程")
            continue

        mid = (i + span / 2.0) % n_rays
        ang = robot_yaw + 2 * math.pi * mid / n_rays
        # 门的位置落在墙线上
        mx, my = rx + math.cos(ang) * wd, ry + math.sin(ang) * wd

        # 沿墙切线方向实测门宽（比"角度跨度 × 墙距"准，
        # 因为边缘射线会打到门框，角度法会低估）
        tx, ty = -math.sin(ang), math.cos(ang)
        # 切线行走时要在径向取一个小带宽（墙前/墙上/墙后都探），
        # 否则门心落在墙内侧 0.05m 时，切线会一直贴着墙内侧走、永远打不到墙
        # （实测量出 2.45m 净空的假门就是这么来的）
        band = (-0.10, 0.0, 0.10, 0.20)
        side_free = []
        for sign in (+1, -1):
            d = 0.0
            last = 0.0
            while d < max_w:
                d += res * 0.5
                hit = False
                for ro in band:
                    cx, cy = acc.to_cell(mx + sign * tx * d + math.cos(ang) * ro,
                                         my + sign * ty * d + math.sin(ang) * ro)
                    if not (0 <= cx < acc.n and 0 <= cy < acc.n) or raw[cy, cx]:
                        hit = True
                        break
                if hit:
                    break
                last = d
            side_free.append(last)
        # 门宽 = 门心到两侧墙的距离之**和**（不是 2×min，也不是 2×max）
        #   2×max 会把墙角（一侧长一侧短）误判成宽门
        #   2×min 会把偏心门（门心不在门正中）严重低估
        width = side_free[0] + side_free[1]
        half = width / 2.0
        if debug:
            print(f"   门心=({mx:+.2f},{my:+.2f}) 两侧净空={side_free} 宽={width:.2f}")
        if not (min_w <= width <= max_w):
            if debug: print(f"   拒绝：门宽 {width:.2f} 不在 [{min_w}, {max_w}]")
            continue

        # 门两侧必须是同一面墙：沿切线各走 (半宽+0.25m)，
        # 那个点既要被占据，径向距离又要和门差不多。
        # 墙角处切线方向会拐到另一面墙，径向距离差很大 → 排除（这是剩下的误报来源）
        # 同样要用径向带宽采样：单点采样会因为门心落在墙内侧 0.05m 而打不到墙
        same_wall = True
        for k, sign in enumerate((+1, -1)):
            found = False
            for ro in band:
                px = mx + sign * tx * (side_free[k] + 0.25) + math.cos(ang) * ro
                py = my + sign * ty * (side_free[k] + 0.25) + math.sin(ang) * ro
                cx, cy = acc.to_cell(px, py)
                if not (0 <= cx < acc.n and 0 <= cy < acc.n):
                    continue
                if raw[cy, cx] and abs(math.hypot(px - rx, py - ry) - wd) <= 0.45:
                    found = True
                    break
            if not found:
                same_wall = False
                break
        if not same_wall:
            if debug: print("   拒绝：门两侧不是同一面墙")
            continue

        # 门后要有可通行空间
        beyond = 0
        for s in np.arange(wd + res, wd + 2.5, res):
            cx, cy = acc.to_cell(rx + math.cos(ang) * s, ry + math.sin(ang) * s)
            if 0 <= cx < acc.n and 0 <= cy < acc.n and not occ[cy, cx]:
                beyond += 1
        if beyond < 5:
            if debug: print(f"   拒绝：门后可通行格 {beyond} < 5")
            continue
        if debug: print(f"   ✅ 接受 conf={conf:.2f}")
        conf = 0.5
        conf += 0.2 if min_w <= width <= 1.8 else 0.08
        conf += min(0.2, beyond / 40.0)
        conf += 0.1 if abs(s1 - s2) < 0.2 else 0.0
        cands.append({
            "x": round(mx, 2), "y": round(my, 2),
            "heading": round(ang, 3), "width": round(width, 2),
            "dist": round(wd, 2), "conf": round(min(0.99, conf), 2),
            "beyond_free_cells": beyond, "hits": span,
        })

    # 去重：同一扇门会被相邻射线组命中多次
    merged: List[Dict] = []
    for c in sorted(cands, key=lambda c: -c["conf"]):
        hit = None
        for m in merged:
            if math.hypot(c["x"] - m["x"], c["y"] - m["y"]) < 0.8:
                hit = m
                break
        if hit is None:
            merged.append(dict(c))
        else:
            hit["hits"] = hit.get("hits", 0) + c.get("hits", 0)
    merged.sort(key=lambda c: (-c["conf"], c["dist"]))
    return merged


def best_door(cands: List[Dict]) -> Optional[Dict]:
    """综合置信度和距离挑最可能的那扇门。"""
    if not cands:
        return None
    def score(c):
        return c["conf"] * 1.0 - min(1.0, c["dist"] / 12.0) * 0.35
    return max(cands, key=score)
