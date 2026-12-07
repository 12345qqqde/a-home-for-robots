"""metis_sim.world —— 可快速搭建的虚拟环境（2.5D 场景 + 虚拟狗传感器仿真）

纯 numpy 实现，无外部依赖：
  * 场景 = 墙段 + 障碍箱体（轴对齐或旋转），三套预设：warehouse / office / exhibition
  * 虚拟双目相机 -> RGB + 深度（列光线投射，Doom 风格，~10ms/帧 @192x120）
  * 虚拟激光雷达 -> 360 线水平扫描（同一几何求交）
  * 占据栅格更新（Bresenham 射线标记 free / occupied）
"""

import math

import numpy as np


# ---------------------------------------------------------------- 场景定义
def _rect_segments(cx, cy, w, h, ang=0.0):
    """矩形 4 条边 -> 线段列表 [(x1,y1,x2,y2)]，ang 为弧度（逆时针）。"""
    c, s = math.cos(ang), math.sin(ang)
    hw, hh = w / 2.0, h / 2.0
    pts = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    pts = [(cx + c * x - s * y, cy + s * x + c * y) for x, y in pts]
    return [
        (pts[0][0], pts[0][1], pts[1][0], pts[1][1]),
        (pts[1][0], pts[1][1], pts[2][0], pts[2][1]),
        (pts[2][0], pts[2][1], pts[3][0], pts[3][1]),
        (pts[3][0], pts[3][1], pts[0][0], pts[0][1]),
    ]


def _perimeter(w, h, thickness=0.0):
    t = max(thickness, 0.0)
    return [
        (0.0, 0.0, w, 0.0),
        (w, 0.0, w, h),
        (w, h, 0.0, h),
        (0.0, h, 0.0, 0.0),
    ] if t == 0 else [
        (-t, -t, w + t, -t), (w + t, -t, w + t, h + t),
        (w + t, h + t, -t, h + t), (-t, h + t, -t, -t),
    ]


PRESETS = {
    "warehouse": {
        "size": (16.0, 12.0),
        "wall_h": 3.0,
        "start": (1.6, 1.6, 0.35),
        "walls": _perimeter(16.0, 12.0),
        "boxes": [
            # 三排货架（中间留出通道）
            dict(cx=8.0, cy=3.2, w=11.0, h=0.7, ang=0.0, kind="shelf", color="#b08968"),
            dict(cx=8.0, cy=6.0, w=11.0, h=0.7, ang=0.0, kind="shelf", color="#b08968"),
            dict(cx=8.0, cy=8.8, w=11.0, h=0.7, ang=0.0, kind="shelf", color="#b08968"),
            # 立柱
            dict(cx=4.0, cy=4.8, w=0.5, h=0.5, kind="pillar", color="#7d6b91"),
            dict(cx=12.0, cy=4.8, w=0.5, h=0.5, kind="pillar", color="#7d6b91"),
            dict(cx=4.0, cy=7.6, w=0.5, h=0.5, kind="pillar", color="#7d6b91"),
            dict(cx=12.0, cy=7.6, w=0.5, h=0.5, kind="pillar", color="#7d6b91"),
            dict(cx=5.0, cy=10.6, w=1.4, h=1.0, kind="crate", color="#c9a227"),
            dict(cx=11.0, cy=10.6, w=1.4, h=1.0, kind="crate", color="#c9a227"),
        ],
    },
    "office": {
        "size": (14.0, 10.0),
        "wall_h": 2.8,
        "start": (1.4, 1.4, 0.3),
        "walls": _perimeter(14.0, 10.0) + [
            # 内墙（门洞按段切开）
            (6.0, 2.0, 6.0, 4.0), (6.0, 5.0, 6.0, 8.0),
            (10.0, 2.0, 10.0, 5.0), (10.0, 6.0, 10.0, 8.0),
            (2.0, 5.2, 6.0, 5.2),
        ],
        "boxes": [
            dict(cx=2.4, cy=2.6, w=1.5, h=0.8, kind="desk", color="#8d99ae"),
            dict(cx=2.4, cy=4.2, w=1.5, h=0.8, kind="desk", color="#8d99ae"),
            dict(cx=8.2, cy=2.6, w=1.5, h=0.8, kind="desk", color="#8d99ae"),
            dict(cx=8.2, cy=4.2, w=1.5, h=0.8, kind="desk", color="#8d99ae"),
            dict(cx=12.2, cy=6.6, w=1.2, h=0.6, kind="desk", color="#8d99ae"),
            dict(cx=7.8, cy=8.4, w=0.8, h=0.8, kind="plant", color="#2a9d8f"),
            dict(cx=13.0, cy=2.2, w=1.0, h=0.5, kind="cabinet", color="#6d8ea0"),
        ],
    },
    "exhibition": {
        "size": (18.0, 12.0),
        "wall_h": 3.2,
        "start": (2.0, 2.0, 0.5),
        "walls": _perimeter(18.0, 12.0),
        "boxes": [
            dict(cx=5.0, cy=3.5, w=1.6, h=1.0, ang=0.25, kind="exhibit", color="#e9c46a"),
            dict(cx=9.0, cy=3.0, w=1.2, h=1.2, ang=0.0, kind="exhibit", color="#e76f51"),
            dict(cx=13.0, cy=3.6, w=1.8, h=0.9, ang=-0.2, kind="exhibit", color="#e9c46a"),
            dict(cx=4.0, cy=6.5, w=2.0, h=0.8, ang=0.0, kind="booth", color="#4a9db5"),
            dict(cx=9.5, cy=6.2, w=0.9, h=0.9, ang=0.4, kind="exhibit", color="#e76f51"),
            dict(cx=14.5, cy=6.8, w=2.2, h=0.8, ang=0.15, kind="booth", color="#4a9db5"),
            dict(cx=6.5, cy=9.5, w=1.4, h=1.0, ang=-0.3, kind="exhibit", color="#2a9d8f"),
            dict(cx=12.0, cy=9.8, w=1.6, h=1.0, ang=0.1, kind="exhibit", color="#2a9d8f"),
        ],
    },
}

KIND_COLORS = {
    "wall": "#8a8377", "shelf": "#b08968", "pillar": "#7d6b91",
    "crate": "#c9a227", "desk": "#8d99ae", "plant": "#2a9d8f",
    "cabinet": "#6d8ea0", "exhibit": "#e9c46a", "booth": "#4a9db5",
}


class World:
    def __init__(self, name="warehouse"):
        if name not in PRESETS:
            raise KeyError(f"unknown scene {name!r}; choose from {list(PRESETS)}")
        cfg = PRESETS[name]
        self.name = name
        self.size = cfg["size"]
        self.wall_h = cfg["wall_h"]
        self.start = cfg["start"]
        self.walls = list(cfg["walls"])
        self.boxes = list(cfg["boxes"])
        segs, kinds, colors = [], [], []
        for w in self.walls:
            segs.append(w)
            kinds.append("wall")
            colors.append(KIND_COLORS["wall"])
        for b in self.boxes:
            for s in _rect_segments(b["cx"], b["cy"], b["w"], b["h"], b.get("ang", 0.0)):
                segs.append(s)
                kinds.append(b.get("kind", "box"))
                colors.append(b.get("color", KIND_COLORS.get(b.get("kind", "box"), "#888")))
        self.segs = np.asarray(segs, dtype=np.float64)          # (S,4)
        self.kinds = np.asarray(kinds, dtype=object)
        self.colors = np.asarray(colors, dtype=object)

    # ------------------------------------------------------------ 几何
    def intersect(self, ox, oy, dx, dy, max_d=30.0):
        """dx,dy 数组 (R,2) 或标量；返回每个方向最近命中距离 (R,) 与段索引 (R,)。

        向量化：对每个方向求与 S 条线段交点，取 t>0 且 u∈[0,1] 的最小 t。
        """
        dx = np.atleast_1d(np.asarray(dx, dtype=np.float64))
        dy = np.atleast_1d(np.asarray(dy, dtype=np.float64))
        ox = np.atleast_1d(np.asarray(ox, dtype=np.float64))
        oy = np.atleast_1d(np.asarray(oy, dtype=np.float64))
        s = self.segs
        p1x, p1y, p2x, p2y = s[:, 0], s[:, 1], s[:, 2], s[:, 3]
        ex, ey = p2x - p1x, p2y - p1y
        denom = ex[None, :] * dy[:, None] - ey[None, :] * dx[:, None]   # (R,S)
        num = ex[None, :] * (p1y[None, :] - oy[:, None]) - ey[None, :] * (p1x[None, :] - ox[:, None])
        t = np.divide(num, denom, out=np.full_like(denom, np.inf), where=np.abs(denom) > 1e-12)
        with np.errstate(invalid="ignore"):
            qx = ox[:, None] + t * dx[:, None]
            qy = oy[:, None] + t * dy[:, None]
        ux = np.divide(qx - p1x[None, :], ex[None, :], out=np.full_like(qx, np.nan),
                       where=np.abs(ex)[None, :] > 1e-9)
        uy = np.divide(qy - p1y[None, :], ey[None, :], out=np.full_like(qy, np.nan),
                       where=np.abs(ey)[None, :] > 1e-9)
        u = np.where(np.abs(ex)[None, :] > 1e-9, ux, uy)
        ok = ((t > 1e-6) & (t < max_d) & (u >= -1e-6) & (u <= 1 + 1e-6)
              & np.isfinite(t) & np.isfinite(u))
        t = np.where(ok, t, np.inf)
        idx = np.argmin(t, axis=1)
        best = t[np.arange(t.shape[0]), idx]
        return np.where(np.isfinite(best), best, max_d), idx

    # ------------------------------------------------------------ 自由空间
    def cell_free(self, x, y, pad=0.15):
        d, _ = self.intersect(x, y, np.array([1.0, 0.0]), np.array([0.0, 1.0]))
        return min(d[0], d[1]) > pad

    # ------------------------------------------------------------ 渲染
    def render(self, x, y, yaw, W=192, H=120, hfov=1.9, cam_h=0.35, max_d=14.0):
        """列光线投射渲染 RGB + 深度。返回 (rgb uint8 (H,W,3), depth uint8 (H,W), dist float32 (H,W))"""
        fx = (W / 2.0) / math.tan(hfov / 2.0)
        u = np.arange(W, dtype=np.float64)
        ang = np.arctan((u - W / 2.0) / fx)
        dirs = np.stack([np.cos(yaw + ang), np.sin(yaw + ang)], axis=1)  # (W,2)
        d, seg_idx = self.intersect(x, y, dirs[:, 0], dirs[:, 1], max_d=max_d)
        d = np.maximum(d, 0.05)

        # 背景 / 地板 / 天花板
        img = np.zeros((H, W, 3), dtype=np.float64)
        img[:] = np.array([18, 20, 26], dtype=np.float64)
        # 每列：墙底(远处地面线)与墙顶
        floor_y = H / 2.0 + (cam_h * fx) / d          # 地平线在 H/2，地面行
        wall_h_pix = (self.wall_h - cam_h) * fx / d
        wall_top = floor_y - wall_h_pix
        r = np.arange(H, dtype=np.float64)[:, None]
        # 地板：从墙底往下
        fm = ((r > floor_y[None, :]) & (r <= H))[..., None]
        img = np.where(fm, np.array([38, 42, 50], dtype=np.float64)[None, None, :], img)
        # 地面网格线（基于屏幕行近似）
        grid = ((((r > floor_y[None, :]) & (r <= H)) & ((((r - floor_y[None, :]) / 6.0).astype(int) % 2) == 0)))[..., None]
        img = np.where(grid, np.array([48, 54, 64], dtype=np.float64)[None, None, :], img)
        # 墙：在 wall_top..floor_y 之间
        wall_mask = (r >= wall_top[None, :]) & (r <= floor_y[None, :])
        base = np.zeros((H, W, 3), dtype=np.float64)
        for k in np.unique(seg_idx):
            m = seg_idx == k
            if not m.any():
                continue
            col = np.array(_hex_to_rgb(self.colors[k]), dtype=np.float64)
            shade = np.clip(1.25 - d[m] / 9.0, 0.25, 1.2)
            base[:, m] = np.outer(shade, col)
        img = np.where(wall_mask[..., None], base, img)
        # 墙顶压暗
        img = img * np.clip(1.0 - 0.35 * (1.0 - np.clip((r - wall_top[None, :]) / np.maximum(wall_h_pix[None, :], 1), 0, 1)), 0.0, 1.0)[..., None]
        # 深度图（三通道灰度）
        depth = (255.0 * np.clip(1.0 - d / max_d, 0.0, 1.0))[None, :].repeat(H, axis=0)
        dist = np.repeat(d[None, :], H, axis=0)
        rgb = np.clip(img, 0, 255).astype(np.uint8)
        depth = np.clip(depth, 0, 255).astype(np.uint8)
        return rgb, depth, dist.astype(np.float32)

    # ------------------------------------------------------------ 激光
    def lidar(self, x, y, n=360, max_d=10.0):
        ang = np.linspace(-math.pi, math.pi, n, endpoint=False)
        dirs = np.stack([np.cos(ang), np.sin(ang)], axis=1)
        d, _ = self.intersect(x, y, dirs[:, 0], dirs[:, 1], max_d=max_d)
        return np.minimum(d, max_d).astype(np.float32)


def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- 占据栅格
class OccupancyGrid:
    def __init__(self, w, h, res=0.1):
        self.res = res
        self.w = int(w / res)
        self.h = int(h / res)
        self.occ = np.zeros((self.h, self.w), dtype=np.int8)   # 0 unknown, 1 free, 2 occupied

    def update(self, x, y, ranges, n_rays=None, max_d=10.0, hit_margin=0.06):
        n = len(ranges)
        ang = np.linspace(-math.pi, math.pi, n, endpoint=False)
        cur = [(int(x / self.res), int(y / self.res))]
        for a, r in zip(ang, ranges):
            steps = int(r / self.res)
            dx, dy = math.cos(a), math.sin(a)
            px, py = x, y
            for s in range(1, steps):
                px += dx * self.res
                py += dy * self.res
                cx, cy = int(px / self.res), int(py / self.res)
                if 0 <= cx < self.w and 0 <= cy < self.h and self.occ[cy, cx] == 0:
                    self.occ[cy, cx] = 1
            hx, hy = x + dx * max(r - hit_margin, 0), y + dy * max(r - hit_margin, 0)
            cx, cy = int(hx / self.res), int(hy / self.res)
            if 0 <= cx < self.w and 0 <= cy < self.h:
                self.occ[cy, cx] = 2

    def stats(self):
        known = int((self.occ > 0).sum())
        occ = int((self.occ == 2).sum())
        free = int((self.occ == 1).sum())
        return {"known_cells": known, "free": free, "occupied": occ,
                "coverage": round(known / max(self.w * self.h, 1), 4)}


if __name__ == "__main__":
    w = World("warehouse")
    rgb, depth, dist = w.render(1.6, 1.6, 0.35)
    print("rgb", rgb.shape, rgb.mean(axis=(0, 1)))
    print("depth", depth.shape, "min/max", depth.min(), depth.max())
    print("lidar", w.lidar(1.6, 1.6).shape, w.lidar(1.6, 1.6)[:5])
    g = OccupancyGrid(*w.size)
    g.update(1.6, 1.6, w.lidar(1.6, 1.6))
    print("grid", g.stats())
