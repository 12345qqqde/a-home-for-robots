"""激光雷达避障：读 /lidar_points 点云 → 5 扇区障碍距离 → 避障决策。

雷达规格（Vbot DEV 极客版）：16 线、0.2–40m、水平 360°、垂直 40.5°、905nm
点云格式：point_stride=26，字段 x(F32@0) y(F32@4) z(F32@8) intensity(F32@12)
          ring(U16@16) timestamp(F64@18)

⚠️ 雷达驱动开机可能不启动，需要重启机器狗。
    重启前 /lidar_points 不存在，重启后 5Hz 正常。

用法：
    from robot_dog.lidar import LidarObstacle
    lid = LidarObstacle()
    field = lid.read()                    # 5 扇区距离
    decision = lid.decide(desired_vx=0.2)  # 避障修正后的速度
"""
from __future__ import annotations

import math
import re
import struct
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import numpy as np

from .mission import Aorta, _field

SECTORS = ("far_left", "left", "center", "right", "far_right")
# 扇区角度边界（度），左正右负
SECTOR_BOUNDS = (-180, -45, -15, 15, 45, 180)


@dataclass
class LidarConfig:
    """雷达避障配置。"""

    # 有效距离范围（雷达规格 0.2-40m）
    # 0.45m 起：雷达在头顶，机身后部/腿部会在 0.3m 左右形成自身遮挡（实测 ang≈±137°）
    min_range: float = 0.45
    max_range: float = 20.0
    # 只看这个高度范围，避开地面和天花板
    z_min: float = -0.30
    z_max: float = 1.20
    # 避障阈值
    stop_distance: float = 0.40     # 近于此停（0.4m 是安全下限）
    slow_distance: float = 0.90     # 近于此减速
    turn_clear: float = 1.50        # 侧面至少这么空才敢转
    # 速度限制（周围复杂时用小幅度）
    max_vx: float = 0.20
    max_wz: float = 0.30
    turn_speed: float = 0.25
    slow_factor: float = 0.45
    reverse_speed: float = -0.10


@dataclass
class ObstacleField:
    """5 扇区最近障碍距离（米）。inf 表示无障碍。"""

    distances: Dict[str, float] = field(
        default_factory=lambda: {s: float("inf") for s in SECTORS}
    )
    n_points: int = 0
    stamp: float = field(default_factory=time.time)

    def min_distance(self) -> float:
        return min(self.distances.values())

    def to_dict(self) -> Dict:
        return {k: (round(v, 2) if math.isfinite(v) else None)
                for k, v in self.distances.items()}


@dataclass
class AvoidDecision:
    linear_x: float
    angular_z: float
    reason: str
    blocked: bool = False
    field: Optional[ObstacleField] = None

    def to_dict(self) -> Dict:
        return {
            "linear_x": round(self.linear_x, 3),
            "angular_z": round(self.angular_z, 3),
            "blocked": self.blocked,
            "reason": self.reason,
            "sectors": self.field.to_dict() if self.field else None,
        }


class LidarObstacle:
    """激光雷达避障。"""

    def __init__(self, aorta: Optional[Aorta] = None,
                 config: Optional[LidarConfig] = None) -> None:
        self.aorta = aorta or Aorta()
        self.config = config or LidarConfig()
        self._last_field: Optional[ObstacleField] = None

    # ------------------------------------------------------------------ 读点云

    def read_raw(self, timeout: float = 12.0) -> str:
        """订阅一帧点云的原始文本。"""
        return self.aorta.echo("/lidar_points", count=1, timeout=timeout)

    def parse(self, raw: str) -> Optional[np.ndarray]:
        """把 aorta 输出的点云文本解析成 (N,3) xyz 数组。

        aorta 把 data 输出成字节数组或 hex，需要从文本里恢复。
        解析失败返回 None。
        """
        # 找 data 字段
        m = re.search(r"data:\s*\[([^\]]+)\]", raw, re.S)
        if not m:
            return None
        try:
            nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
        except ValueError:
            return None
        if len(nums) < 26:
            return None

        buf = bytes(nums)
        stride = 26
        n = len(buf) // stride
        if n == 0:
            return None

        pts = np.zeros((n, 3), dtype=np.float32)
        for i in range(n):
            off = i * stride
            try:
                x, y, z = struct.unpack_from("<fff", buf, off)
                pts[i] = (x, y, z)
            except struct.error:
                continue
        return pts

    def to_sectors(self, pts: np.ndarray) -> ObstacleField:
        """点云 → 5 扇区最近障碍距离。"""
        cfg = self.config
        if pts is None or len(pts) == 0:
            return ObstacleField(n_points=0)

        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        # 距离（水平）
        dist = np.sqrt(x ** 2 + y ** 2)
        # 角度：atan2(y, x)，雷达 x 轴朝前时 y 是左
        ang = np.degrees(np.arctan2(y, x))

        mask = (
            (dist >= cfg.min_range)
            & (dist <= cfg.max_range)
            & (z >= cfg.z_min)
            & (z <= cfg.z_max)
        )
        if not mask.any():
            return ObstacleField(n_points=len(pts))

        d = dist[mask]
        a = ang[mask]

        distances: Dict[str, float] = {}
        for i, name in enumerate(SECTORS):
            lo, hi = SECTOR_BOUNDS[i], SECTOR_BOUNDS[i + 1]
            m = (a >= lo) & (a < hi)
            distances[name] = float(d[m].min()) if m.any() else float("inf")

        return ObstacleField(distances=distances, n_points=int(mask.sum()))

    def read(self, timeout: float = 12.0) -> Optional[ObstacleField]:
        """读一帧并转成扇区障碍场。"""
        raw = self.read_raw(timeout)
        pts = self.parse(raw)
        if pts is None:
            return None
        f = self.to_sectors(pts)
        self._last_field = f
        return f

    # ------------------------------------------------------------------ 决策

    def decide(
        self,
        desired_vx: float = 0.0,
        desired_wz: float = 0.0,
        field_: Optional[ObstacleField] = None,
    ) -> AvoidDecision:
        """根据障碍场修正速度指令。

        决策表：
          前方通畅          → 按期望速度走
          前方 < slow       → 减速 + 往空的一侧微调
          前方 < stop       → 停住 + 往空的一侧转
          四面堵死          → 后退
          侧面有障碍想转     → 取消该方向转向
        """
        cfg = self.config
        f = field_ or self._last_field
        if f is None:
            return AvoidDecision(0.0, 0.0, "无雷达数据，停止", blocked=True)

        d = f.distances
        front = d["center"]
        left_clear = min(d["left"], d["far_left"])
        right_clear = min(d["right"], d["far_right"])

        vx = max(-cfg.max_vx, min(cfg.max_vx, desired_vx))
        wz = max(-cfg.max_wz, min(cfg.max_wz, desired_wz))

        # ---- 前方堵塞 ----
        if front < cfg.stop_distance:
            if left_clear > right_clear and left_clear > cfg.turn_clear:
                return AvoidDecision(0.0, cfg.turn_speed,
                                     f"前方 {front:.2f}m 堵塞，左转避让",
                                     blocked=True, field=f)
            if right_clear > cfg.turn_clear:
                return AvoidDecision(0.0, -cfg.turn_speed,
                                     f"前方 {front:.2f}m 堵塞，右转避让",
                                     blocked=True, field=f)
            return AvoidDecision(cfg.reverse_speed, 0.0,
                                 f"前方 {front:.2f}m 堵塞且两侧无路，后退",
                                 blocked=True, field=f)

        # ---- 前方减速 ----
        if front < cfg.slow_distance:
            ang = wz
            if left_clear > right_clear + 0.3:
                ang += 0.15
            elif right_clear > left_clear + 0.3:
                ang -= 0.15
            ang = max(-cfg.max_wz, min(cfg.max_wz, ang))
            return AvoidDecision(vx * cfg.slow_factor, ang,
                                 f"前方 {front:.2f}m 有障碍，减速",
                                 field=f)

        # ---- 侧面避让 ----
        note = "前方通畅"
        if d["left"] < cfg.stop_distance and wz > 0:
            wz = 0.0
            note = f"左侧 {d['left']:.2f}m 有障碍，取消左转"
        if d["right"] < cfg.stop_distance and wz < 0:
            wz = 0.0
            note = f"右侧 {d['right']:.2f}m 有障碍，取消右转"

        return AvoidDecision(vx, wz, note, field=f)


def main() -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(description="激光雷达避障")
    ap.add_argument("--frames", type=int, default=3)
    ap.add_argument("--raw", action="store_true", help="打印原始点云文本")
    args = ap.parse_args()

    lid = LidarObstacle()
    print("=== 激光雷达避障 ===")
    if args.raw:
        raw = lid.read_raw()
        print(raw[:2500])
        return 0

    for i in range(args.frames):
        f = lid.read()
        if f is None:
            print(f"[{i}] 点云解析失败")
            continue
        dec = lid.decide(desired_vx=0.15)
        print(f"[{i}] 点数 {f.n_points}  扇区 {f.to_dict()}")
        print(f"     → vx={dec.linear_x:+.2f} wz={dec.angular_z:+.2f}  "
              f"{dec.reason}{'  [堵塞]' if dec.blocked else ''}")
        time.sleep(0.5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
