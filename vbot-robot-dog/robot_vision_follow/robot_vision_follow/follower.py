"""跟随控制：把检测框位置变成底盘速度指令。

两种控制量：
  * angular.z —— 让人保持在画面水平中心
  * linear.x  —— 保持一个期望距离（远了靠近，近了后退）

距离估计有两条路：
  * 单目：靠检测框宽度反推（粗，受姿态影响）
  * 深度：直接读深度图（准，需要深度相机）

用法：
    ctl = FollowController()
    cmd = ctl.update(box, frame_size)     # 单目
    cmd = ctl.update(box, frame_size, depth_m=1.2)   # 有深度
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


@dataclass
class FollowConfig:
    # 目标距离（米）。有深度时用这个值。
    target_distance: float = 1.0
    # 距离死区：在这个范围内不动，避免抖
    distance_deadband: float = 0.15
    # 水平死区：偏差在这个比例内不转向
    yaw_deadband: float = 0.06
    # 速度上限
    max_linear: float = 0.35
    max_angular: float = 0.8
    # 增益
    k_linear: float = 0.6
    k_angular: float = 1.6
    # 单目距离估计：人在目标距离时检测框宽度占画面的比例
    ref_box_ratio: float = 0.22
    # 丢失目标后继续找多久（秒），超时就停
    lost_timeout: float = 1.5
    # 置信度门限
    min_score: float = 0.45
    # 平滑：新的速度指令占多少权重（0~1），越大越灵敏
    smoothing: float = 0.5


@dataclass
class CmdVel:
    """底盘速度指令，和 ROS 的 geometry_msgs/Twist 对应。"""

    linear_x: float = 0.0
    angular_z: float = 0.0
    reason: str = ""

    def to_dict(self) -> Dict:
        return {
            "linear_x": round(self.linear_x, 3),
            "angular_z": round(self.angular_z, 3),
            "reason": self.reason,
        }


class FollowController:
    """把检测结果变成速度指令。"""

    def __init__(self, config: Optional[FollowConfig] = None) -> None:
        self.config = config or FollowConfig()
        self._last_seen = 0.0
        self._lin = 0.0
        self._ang = 0.0
        self.target_id: Optional[int] = None
        self.tracking = False

    # ------------------------------------------------------------------ 目标选择

    def pick_target(self, dets, frame_size: Tuple[int, int]) -> Optional[Dict]:
        """选跟随目标。

        策略：优先跟已经锁定的目标（按 IoU 匹配），否则选最靠近画面中心、
        置信度够高的那个。这样人走动时不会在多个人之间跳。
        """
        cfg = self.config
        w, h = frame_size
        cands = [d for d in dets if d["score"] >= cfg.min_score]
        if not cands:
            return None

        if self.target_id is not None and self._last_box is not None:
            best, best_iou = None, 0.0
            for d in cands:
                iou = _iou(d["box"], self._last_box)
                if iou > best_iou:
                    best, best_iou = d, iou
            if best is not None and best_iou > 0.3:
                return best  # 锁定目标还在，不换人

        # 重新选：离画面中心最近的
        cx = w / 2.0
        cands.sort(key=lambda d: abs((d["box"][0] + d["box"][2]) / 2.0 - cx))
        return cands[0]

    # ------------------------------------------------------------------ 控制

    def update(
        self,
        dets,
        frame_size: Tuple[int, int],
        depth_m: Optional[float] = None,
    ) -> CmdVel:
        """根据检测结果算速度指令。

        dets: detector.detect_persons() 的输出
        frame_size: (w, h)
        depth_m: 目标到相机的距离（米），有深度相机时传
        """
        cfg = self.config
        w, h = frame_size
        now = time.time()

        target = self.pick_target(dets, frame_size)

        if target is None:
            # 丢失目标
            if now - self._last_seen > cfg.lost_timeout:
                self._lin *= 0.5
                self._ang *= 0.5
                if abs(self._lin) < 1e-3:
                    self._lin = 0.0
                if abs(self._ang) < 1e-3:
                    self._ang = 0.0
                self.target_id = None
                self.tracking = False
                return CmdVel(self._lin, self._ang, "目标丢失，停止")
            return CmdVel(self._lin, self._ang, "短暂丢失，保持")

        self._last_seen = now
        self._last_box = target["box"]
        self.target_id = target.get("id")
        self.tracking = True

        x1, y1, x2, y2 = target["box"]
        cx = (x1 + x2) / 2.0
        bw = max(x2 - x1, 1.0)

        # ---- 转向：让目标回到水平中心 ----
        # 归一化偏差：-1（最左）~ +1（最右）
        err_x = (cx - w / 2.0) / (w / 2.0)
        if abs(err_x) < cfg.yaw_deadband:
            ang = 0.0
        else:
            # 目标在右（err_x>0）→ 需要右转 → angular.z 为负（ROS 约定逆时针为正）
            ang = -cfg.k_angular * err_x
        ang = _clamp(ang, -cfg.max_angular, cfg.max_angular)

        # ---- 前进/后退：保持距离 ----
        if depth_m is not None and depth_m > 0:
            dist = depth_m
            dist_err = dist - cfg.target_distance
        else:
            # 单目：框越宽越近。用参考比例反推一个等效距离。
            ratio = bw / float(w)
            dist = cfg.target_distance * (cfg.ref_box_ratio / max(ratio, 1e-6))
            dist_err = dist - cfg.target_distance

        if abs(dist_err) < cfg.distance_deadband:
            lin = 0.0
        else:
            lin = cfg.k_linear * dist_err
        lin = _clamp(lin, -cfg.max_linear, cfg.max_linear)

        # ---- 平滑 ----
        s = cfg.smoothing
        self._lin = s * lin + (1 - s) * self._lin
        self._ang = s * ang + (1 - s) * self._ang

        reason = []
        if ang != 0:
            reason.append("右转" if ang < 0 else "左转")
        if lin != 0:
            reason.append("前进" if lin > 0 else "后退")
        if not reason:
            reason.append("目标在位")

        src = "深度" if depth_m else "框宽"
        return CmdVel(self._lin, self._ang, f"{' '.join(reason)}（距离 {dist:.2f}m，{src}）")

    def stop(self) -> CmdVel:
        self._lin = 0.0
        self._ang = 0.0
        self.target_id = None
        self.tracking = False
        return CmdVel(0.0, 0.0, "手动停止")

    # 内部状态
    _last_box = None


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / max(ua, 1e-9)
