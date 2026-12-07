"""与中间件无关的纯数据结构。

所有模块只依赖这里的数据类，不直接依赖 ROS 消息。
上真机时由 nodes 层把 ROS 消息转成这些类型，或反之。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Tuple


@dataclass
class BBox:
    """像素坐标下的检测框，原点在图像左上角。"""

    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return float(self.x2 - self.x1)

    @property
    def height(self) -> float:
        return float(self.y2 - self.y1)

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> Tuple[float, float]:
        return ((self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0)

    @classmethod
    def from_array(cls, arr) -> "BBox":
        return cls(float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3]))

    def to_array(self) -> Tuple[float, float, float, float]:
        return (self.x1, self.y1, self.x2, self.y2)


@dataclass
class Block:
    """一个候选方块的完整描述，包含图像信息和三维位姿。"""

    id: str
    class_id: int
    class_name: str
    bbox: BBox
    confidence: float
    centroid: Tuple[float, float, float]  # 相机坐标系，单位 m
    size: Tuple[float, float, float]  # 长、宽、高，单位 m
    yaw: float  # 绕相机光轴的朝向，单位 rad
    graspable: bool
    visibility: float  # 0~1，可见比例
    stamp: float  # 秒级时间戳

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["bbox"] = self.bbox.to_array()
        return d


@dataclass
class AuthResult:
    """人员核验结果。authorized 为 True 才允许进入抓取流程。"""

    person_id: str
    authorized: bool
    liveness: bool
    liveness_score: float
    quality: float
    confidence: float
    stamp: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Grasp:
    """一个候选抓取：位置、姿态、开度、评分。"""

    position: Tuple[float, float, float]
    rotation: Tuple[Tuple[float, float, float], ...]  # 3x3 旋转矩阵
    width: float
    score: float
    approach: Tuple[float, float, float]  # 接近方向，单位向量
    tag: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PoseStamped:
    """带时间戳的刚体位姿。"""

    stamp: float
    position: Tuple[float, float, float]
    rotation: Tuple[Tuple[float, float, float], ...]  # 3x3


@dataclass
class HealthReport:
    """supervisor 对全链路健康度的一次汇总。"""

    stamp: float
    stage: str
    confidence: float
    action: str
    reason: str
    counters: Dict[str, int] = field(default_factory=dict)
