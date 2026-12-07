"""坐标变换工具：四元数、旋转矩阵、相机系到基座系的转换。"""
from __future__ import annotations

import math
from typing import Iterable, Tuple

import numpy as np

Vec3 = Tuple[float, float, float]
Mat3 = Tuple[Vec3, Vec3, Vec3]


def quat_to_mat(qx: float, qy: float, qz: float, qw: float) -> np.ndarray:
    """四元数 (x, y, z, w) → 3x3 旋转矩阵。"""
    n = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw)
    if n < 1e-12:
        return np.eye(3)
    qx, qy, qz, qw = qx / n, qy / n, qz / n, qw / n
    return np.array(
        [
            [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
            [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
            [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)],
        ],
        dtype=np.float64,
    )


def mat_to_quat(m: np.ndarray) -> Tuple[float, float, float, float]:
    """3x3 旋转矩阵 → 四元数 (x, y, z, w)。"""
    m = np.asarray(m, dtype=np.float64)
    t = float(np.trace(m))
    if t > 0:
        s = math.sqrt(t + 1.0) * 2
        qw = 0.25 * s
        qx = (m[2, 1] - m[1, 2]) / s
        qy = (m[0, 2] - m[2, 0]) / s
        qz = (m[1, 0] - m[0, 1]) / s
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = math.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        qw = (m[2, 1] - m[1, 2]) / s
        qx = 0.25 * s
        qy = (m[0, 1] + m[1, 0]) / s
        qz = (m[0, 2] + m[2, 0]) / s
    elif m[1, 1] > m[2, 2]:
        s = math.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        qw = (m[0, 2] - m[2, 0]) / s
        qx = (m[0, 1] + m[1, 0]) / s
        qy = 0.25 * s
        qz = (m[1, 2] + m[2, 1]) / s
    else:
        s = math.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        qw = (m[1, 0] - m[0, 1]) / s
        qx = (m[0, 2] + m[2, 0]) / s
        qy = (m[1, 2] + m[2, 1]) / s
        qz = 0.25 * s
    return (qx, qy, qz, qw)


def invert(m: np.ndarray, t: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """刚体变换求逆：R' = R^T，t' = -R^T t。"""
    r_inv = np.asarray(m, dtype=np.float64).T
    return r_inv, -r_inv @ np.asarray(t, dtype=np.float64)


def transform_point(m: np.ndarray, t: np.ndarray, p: Iterable[float]) -> np.ndarray:
    """把点从相机系变换到基座系：p_base = R @ p_cam + t。"""
    return np.asarray(m, dtype=np.float64) @ np.asarray(p, dtype=np.float64) + np.asarray(t, dtype=np.float64)


def transform_direction(m: np.ndarray, v: Iterable[float]) -> np.ndarray:
    """方向向量只做旋转，不平移。"""
    return np.asarray(m, dtype=np.float64) @ np.asarray(v, dtype=np.float64)


def approach_rotation(approach: Iterable[float], yaw: float = 0.0) -> np.ndarray:
    """构造末端姿态：z 轴对齐接近方向（朝物体），x 轴由 yaw 决定。

    机械臂夹爪通常以 z 轴为接近轴，这里把接近向量转到 z 上，
    再绕 z 旋转 yaw 让夹爪开口方向与方块长边对齐。
    """
    a = np.asarray(approach, dtype=np.float64)
    n = np.linalg.norm(a)
    if n < 1e-9:
        raise ValueError("approach vector must be non-zero")
    z = a / n

    # 选一个与 z 不平行的参考向量
    helper = np.array([0.0, 0.0, 1.0]) if abs(z[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    x = np.cross(helper, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)

    base = np.stack([x, y, z], axis=1)

    c, s = math.cos(yaw), math.sin(yaw)
    rot_z = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return base @ rot_z
