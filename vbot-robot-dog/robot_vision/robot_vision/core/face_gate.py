"""人员核验的门控逻辑：质量过滤、主目标选择、多帧投票。

这三件事不依赖具体模型，YuNet / SFace / Silent-Face 只负责给分数，
判据统一放在这里，换模型不用改业务规则。
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Deque, Iterable, List, Optional, Sequence, Tuple

import numpy as np


@dataclass
class QualityReport:
    sharpness: float
    brightness: float
    size_px: float
    ok: bool
    reasons: List[str] = field(default_factory=list)


def _laplacian_variance(gray: np.ndarray) -> float:
    """用 3x3 拉普拉斯核算清晰度，避免依赖 cv2 的具体版本。"""
    if gray.size == 0:
        return 0.0
    k = np.array([[0.0, 1.0, 0.0], [1.0, -4.0, 1.0], [0.0, 1.0, 0.0]], dtype=np.float64)
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    # 手写卷积，避免引入 scipy；图像很小，开销可接受
    patch = (
        gray[0:-2, 0:-2] * k[0, 0]
        + gray[0:-2, 1:-1] * k[0, 1]
        + gray[0:-2, 2:] * k[0, 2]
        + gray[1:-1, 0:-2] * k[1, 0]
        + gray[1:-1, 1:-1] * k[1, 1]
        + gray[1:-1, 2:] * k[1, 2]
        + gray[2:, 0:-2] * k[2, 0]
        + gray[2:, 1:-1] * k[2, 1]
        + gray[2:, 2:] * k[2, 2]
    )
    return float(patch.var())


def quality_gate(
    image: np.ndarray,
    bbox: Tuple[float, float, float, float],
    *,
    min_face_size: float = 80.0,
    min_sharpness: float = 60.0,
    brightness_min: float = 40.0,
    brightness_max: float = 220.0,
) -> QualityReport:
    """四项前置过滤：尺寸、清晰度、亮度。不合格的直接丢弃，不进识别。"""
    x1, y1, x2, y2 = bbox
    x1, y1 = max(0, int(x1)), max(0, int(y1))
    x2, y2 = min(image.shape[1], int(x2)), min(image.shape[0], int(y2))

    reasons: List[str] = []
    size_px = float(max(x2 - x1, y2 - y1))

    if x2 <= x1 or y2 <= y1:
        return QualityReport(0.0, 0.0, 0.0, False, ["人脸框为空"])

    patch = image[y1:y2, x1:x2]
    gray = patch.mean(axis=2) if patch.ndim == 3 else patch
    sharpness = _laplacian_variance(np.asarray(gray, dtype=np.float64))
    brightness = float(np.mean(gray))

    if size_px < min_face_size:
        reasons.append("人脸过小")
    if sharpness < min_sharpness:
        reasons.append("图像模糊")
    if brightness < brightness_min:
        reasons.append("欠曝")
    elif brightness > brightness_max:
        reasons.append("过曝")

    return QualityReport(
        sharpness=sharpness,
        brightness=brightness,
        size_px=size_px,
        ok=not reasons,
        reasons=reasons,
    )


def select_primary_face(faces: Sequence[Tuple[float, float, float, float]]) -> Optional[Tuple[float, float, float, float]]:
    """多人场景选主目标：面积最大，且尽量靠近画面中心。"""
    if not faces:
        return None
    cx_img = 0.0
    cy_img = 0.0
    # bbox 是绝对坐标，这里用相对中心的距离做惩罚
    best, best_score = None, -1e9
    for (x1, y1, x2, y2) in faces:
        area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        # 面积为主，中心距离为辅
        score = area - 0.01 * (cx ** 2 + cy ** 2)
        if score > best_score:
            best, best_score = (x1, y1, x2, y2), score
    return best


class VoteTracker:
    """滑动窗口多帧投票，避免单帧识别跳变。"""

    def __init__(self, window: int = 5, agree: int = 3) -> None:
        self.window = max(1, int(window))
        self.agree = max(1, int(agree))
        self._buf: Deque[str] = deque(maxlen=self.window)

    def update(self, person_id: str) -> Optional[str]:
        self._buf.append(person_id)
        if len(self._buf) < self.window:
            return None
        counts = Counter(self._buf)
        candidate, n = counts.most_common(1)[0]
        return candidate if n >= self.agree else None

    def reset(self) -> None:
        self._buf.clear()

    @property
    def history(self) -> List[str]:
        return list(self._buf)
