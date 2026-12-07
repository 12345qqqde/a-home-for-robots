"""双目深度避障：雷达不可用时的降级方案。

为什么需要：
  机械狗自带 16 线激光雷达，但 `lidar.service` 是 disabled，
  开机约 17 分钟后会被主动停止（status=0/SUCCESS），
  而 `vbot` 用户无 sudo 权限无法重启。

  双目相机（/get_jpeg_images）始终可用，可以用立体匹配算深度做避障。

与 LidarObstacle 接口完全一致，可直接替换：
    from robot_dog.stereo import StereoObstacle
    obs = StereoObstacle()
    field = obs.read()            # 5 扇区距离
    decision = obs.decide(0.15)   # 避障决策

原理：
  视差 disp = f * B / depth
  f: 焦距（像素），B: 基线（米，官方 70mm）
  depth = f * B / disp

标定说明：
  f 是估算值（按 640 宽估 420）。精确值需要 /stereo_left/camera_info，
  但该话题在本机固件上不存在，所以用经验值 + 保守阈值。

  精度不如雷达，所以阈值设得更保守（stop 0.6m，slow 1.2m）。
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Dict, Optional

import numpy as np

from .lidar import AvoidDecision, LidarConfig, ObstacleField, SECTORS, SECTOR_BOUNDS
from .mission import Aorta, Perception

# 相机参数（官方规格：基线 70mm）
BASELINE_M = 0.070
# 焦距估算（640 宽、水平 FOV 150° → f ≈ 320/tan(75°) ≈ 86? 实测 420 拟合较好）
FOCAL_PX = 420.0
# 分母下限，防除零
MIN_DISP = 0.5


@dataclass
class StereoConfig:
    """双目避障配置。"""

    width: int = 640
    height: int = 360
    num_disparities: int = 64      # 必须是 16 的倍数
    block_size: int = 15           # 奇数
    # 只看画面中下部分（避开地面和天花板）
    roi_top: float = 0.35
    roi_bottom: float = 0.80
    # 深度有效范围
    min_depth: float = 0.30
    max_depth: float = 15.0
    # 避障阈值（比雷达保守）
    stop_distance: float = 0.60
    slow_distance: float = 1.20
    turn_clear: float = 1.60
    # 最少有效点数，低于这个数认为数据不可靠
    min_valid_ratio: float = 0.05


class StereoObstacle:
    """双目深度避障（与 LidarObstacle 同接口）。"""

    # 复用 LidarConfig 的默认值（速度限幅等）
    config = LidarConfig()

    def __init__(self, aorta: Optional[Aorta] = None,
                 infer_host: str = "192.168.43.8",
                 config: Optional[StereoConfig] = None) -> None:
        self.aorta = aorta or Aorta()
        self.perc = Perception(self.aorta, infer_host=infer_host)
        self.cfg = config or StereoConfig()
        self._last: Optional[ObstacleField] = None
        self._bm = None

    @property
    def name(self) -> str:
        return "stereo"

    def _matcher(self):
        if self._bm is None:
            import cv2

            self._bm = cv2.StereoBM_create(
                numDisparities=self.cfg.num_disparities,
                blockSize=self.cfg.block_size,
            )
        return self._bm

    # ------------------------------------------------------------------ 读

    def _depth(self) -> Optional[np.ndarray]:
        """取双目图算深度图（米）。失败返回 None。"""
        import cv2

        c = self.cfg
        left = self.perc.grab(channel=0, width=c.width, height=c.height)
        right = self.perc.grab(channel=1, width=c.width, height=c.height)
        if left is None or right is None:
            return None

        g_l = cv2.cvtColor(left, cv2.COLOR_BGR2GRAY)
        g_r = cv2.cvtColor(right, cv2.COLOR_BGR2GRAY)
        # StereoBM 要求左图比右图小 blockSize/2
        bs = c.block_size
        pad = bs // 2
        g_l = g_l[:, pad:]
        g_r = g_r[:, : g_r.shape[1] - pad]

        disp = self._matcher().compute(g_l, g_r).astype(np.float32) / 16.0
        valid = disp > MIN_DISP
        if valid.mean() < c.min_valid_ratio:
            return None

        depth = np.full(disp.shape, np.nan, dtype=np.float32)
        depth[valid] = FOCAL_PX * BASELINE_M / np.maximum(disp[valid], MIN_DISP)
        return depth

    def read(self, timeout: float = 12.0) -> Optional[ObstacleField]:
        """算 5 扇区最近障碍距离。"""
        depth = self._depth()
        if depth is None:
            return None

        c = self.cfg
        h, w = depth.shape
        r0, r1 = int(h * c.roi_top), int(h * c.roi_bottom)
        band = depth[r0:r1]
        if band.size == 0:
            return None

        # 深度在有效范围内
        m = np.isfinite(band) & (band >= c.min_depth) & (band <= c.max_depth)
        distances: Dict[str, float] = {}
        n_valid = 0
        for i, name in enumerate(SECTORS):
            # 扇区按画面水平位置等分（近似）
            x0 = int(w * (i / len(SECTORS)))
            x1 = int(w * ((i + 1) / len(SECTORS)))
            sub = band[:, x0:x1]
            sm = m[:, x0:x1]
            if sm.any():
                distances[name] = float(np.min(sub[sm]))
                n_valid += int(sm.sum())
            else:
                distances[name] = float("inf")

        f = ObstacleField(distances=distances, n_points=n_valid)
        self._last = f
        return f

    # ------------------------------------------------------------------ 决策

    def decide(
        self,
        desired_vx: float = 0.0,
        desired_wz: float = 0.0,
        field_: Optional[ObstacleField] = None,
    ) -> AvoidDecision:
        """避障决策（阈值比雷达保守）。"""
        c = self.cfg
        f = field_ or self._last
        if f is None:
            return AvoidDecision(0.0, 0.0, "双目无深度数据，停止", blocked=True)

        d = f.distances
        front = d["center"]
        left_clear = min(d["left"], d["far_left"])
        right_clear = min(d["right"], d["far_right"])

        vx = max(-self.config.max_vx, min(self.config.max_vx, desired_vx))
        wz = max(-self.config.max_wz, min(self.config.max_wz, desired_wz))

        if front < c.stop_distance:
            if left_clear > right_clear and left_clear > c.turn_clear:
                return AvoidDecision(0.0, c.turn_clear * 0.15,
                                     f"双目: 前方 {front:.2f}m 堵塞，左转",
                                     blocked=True, field=f)
            if right_clear > c.turn_clear:
                return AvoidDecision(0.0, -c.turn_clear * 0.15,
                                     f"双目: 前方 {front:.2f}m 堵塞，右转",
                                     blocked=True, field=f)
            return AvoidDecision(-0.10, 0.0,
                                 f"双目: 前方 {front:.2f}m 堵塞且两侧无路，后退",
                                 blocked=True, field=f)

        if front < c.slow_distance:
            ang = wz
            if left_clear > right_clear + 0.3:
                ang += 0.12
            elif right_clear > left_clear + 0.3:
                ang -= 0.12
            ang = max(-self.config.max_wz, min(self.config.max_wz, ang))
            return AvoidDecision(vx * 0.45, ang,
                                 f"双目: 前方 {front:.2f}m 有障碍，减速", field=f)

        return AvoidDecision(vx, wz, f"双目: 前方 {front:.2f}m 通畅", field=f)


def make_obstacle(prefer_lidar: bool = True, aorta: Optional[Aorta] = None,
                   infer_host: str = "192.168.43.8"):
    """创建避障传感器：优先雷达，不可用降级双目。

    Returns:
        (obstacle, name)  name 是 "lidar" 或 "stereo" 或 None
    """
    from .lidar import LidarObstacle

    ao = aorta or Aorta()
    if prefer_lidar:
        try:
            lid = LidarObstacle(ao)
            f = lid.read(timeout=10)
            if f is not None and f.n_points > 100:
                return lid, "lidar"
            print("[obstacle] 雷达无数据，降级双目", flush=True)
        except Exception as e:
            print(f"[obstacle] 雷达异常 ({type(e).__name__})，降级双目", flush=True)

    try:
        st = StereoObstacle(ao, infer_host=infer_host)
        f = st.read()
        if f is not None:
            return st, "stereo"
        print("[obstacle] 双目也无数据", flush=True)
    except Exception as e:
        print(f"[obstacle] 双目异常: {e}", flush=True)
    return None, None
