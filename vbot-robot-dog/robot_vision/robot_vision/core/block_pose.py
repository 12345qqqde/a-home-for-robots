"""点云处理与位姿解算：方块是已知几何体，用解析法而不是学习网络。

流程：反投影 → 体素降采样 → 统计离群点剔除 → 欧氏聚类 →
      RANSAC 拟合顶面 → PCA 求主轴朝向 → 输出位姿。
每一步都是确定性算法，出问题能定位到具体环节，比黑箱网络好调。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

import numpy as np

Vec3 = Tuple[float, float, float]


def deproject(
    depth: np.ndarray,
    intrinsics: Tuple[float, float, float, float],
    mask: Optional[np.ndarray] = None,
    stride: int = 1,
) -> np.ndarray:
    """像素 + 深度 → 相机系点云。intrinsics = (fx, fy, cx, cy)。"""
    fx, fy, cx, cy = intrinsics
    d = np.asarray(depth, dtype=np.float64)
    h, w = d.shape
    ys, xs = np.mgrid[0:h:stride, 0:w:stride]
    ys = ys.astype(np.float64)
    xs = xs.astype(np.float64)

    z = d[::stride, ::stride]
    valid = np.isfinite(z) & (z > 1e-4)
    if mask is not None:
        valid &= mask[::stride, ::stride].astype(bool)

    x = (xs - cx) * z / fx
    y = (ys - cy) * z / fy
    pts = np.stack([x[valid], y[valid], z[valid]], axis=1)
    return pts


def voxel_downsample(points: np.ndarray, voxel: float) -> np.ndarray:
    """体素降采样，每个体素取一个代表点（均值）。"""
    if len(points) == 0:
        return points.reshape(0, 3)
    if voxel <= 0:
        return np.asarray(points, dtype=np.float64)
    idx = np.floor(points / voxel).astype(np.int64)
    _, inv = np.unique(idx, axis=0, return_inverse=True)
    inv = inv.ravel()
    counts = np.bincount(inv)
    sums = np.zeros((len(counts), 3), dtype=np.float64)
    np.add.at(sums, inv, points)
    return sums / counts[:, None]


def remove_outliers(points: np.ndarray, k: int = 8, std_ratio: float = 2.0) -> np.ndarray:
    """统计离群点剔除：均值距离超过 mean + std_ratio * std 的点丢掉。

    点数很大时先做一次随机降采样再算 kNN，避免 O(n^2) 距离矩阵吃内存。
    """
    pts = np.asarray(points, dtype=np.float64)
    n = len(pts)
    if n <= k + 1:
        return pts

    if n > 2500:
        idx = np.random.default_rng(0).choice(n, size=2500, replace=False)
        pts = pts[idx]
        n = 2500

    diff = pts[:, None, :] - pts[None, :, :]
    dist = np.sqrt(np.sum(diff * diff, axis=2))
    np.fill_diagonal(dist, np.inf)
    k = min(k, n - 1)
    knn = np.partition(dist, k - 1, axis=1)[:, :k]
    mean_dist = knn.mean(axis=1)

    mu, sigma = mean_dist.mean(), mean_dist.std()
    if sigma < 1e-12:
        return pts
    return pts[mean_dist <= mu + std_ratio * sigma]


def euclidean_cluster(points: np.ndarray, eps: float = 0.015, min_points: int = 1) -> List[np.ndarray]:
    """欧氏聚类（DBSCAN 的核心部分），点数大时用 KD 树，退化时走网格。

    优先走 scipy 的 cKDTree，千点量级在毫秒内完成；
    没有 scipy 时退回网格加速的 Python 实现，速度慢一个量级但结果一致。
    """
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) == 0:
        return []

    try:
        from scipy.spatial import cKDTree
        from scipy.sparse.csgraph import connected_components
        from scipy.sparse import coo_matrix
    except Exception:  # pragma: no cover - 环境缺依赖时才走到
        return _euclidean_cluster_grid(pts, eps, min_points)

    tree = cKDTree(pts)
    pairs = tree.query_pairs(eps, output_type="ndarray")
    if len(pairs) == 0:
        return [pts] if len(pts) >= max(1, min_points) else []

    n = len(pts)
    adj = coo_matrix(
        (np.ones(len(pairs), dtype=np.int8), (pairs[:, 0], pairs[:, 1])),
        shape=(n, n),
    )
    n_comp, labels = connected_components(adj, directed=False)

    clusters = [pts[labels == i] for i in range(n_comp)]
    return [c for c in clusters if len(c) >= max(1, min_points)]


def _euclidean_cluster_grid(points: np.ndarray, eps: float, min_points: int) -> List[np.ndarray]:
    """无 scipy 时的网格加速实现，逐桶扩展连通分量。"""
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) == 0:
        return []

    grid: dict[Tuple[int, int, int], List[int]] = {}
    inv = 1.0 / max(eps, 1e-6)
    keys = np.floor(pts * inv).astype(np.int64)
    for i, key in enumerate(map(tuple, keys)):
        grid.setdefault(key, []).append(i)

    labels = np.full(len(pts), -1, dtype=np.int32)
    label = 0
    offsets = [(dx, dy, dz) for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)]

    for start in range(len(pts)):
        if labels[start] != -1:
            continue
        stack = [start]
        labels[start] = label
        members = [start]
        while stack:
            cur = stack.pop()
            key = tuple(keys[cur])
            for off in offsets:
                bucket = grid.get((key[0] + off[0], key[1] + off[1], key[2] + off[2]))
                if not bucket:
                    continue
                for j in bucket:
                    if labels[j] != -1:
                        continue
                    if np.linalg.norm(pts[j] - pts[cur]) <= eps:
                        labels[j] = label
                        members.append(j)
                        stack.append(j)
        label += 1

    clusters = [pts[labels == i] for i in range(label)]
    return [c for c in clusters if len(c) >= max(1, min_points)]


def fit_plane_ransac(
    points: np.ndarray,
    *,
    threshold: float = 0.004,
    iterations: int = 100,
    rng: Optional[np.random.Generator] = None,
    preferred_normal: Optional[Iterable[float]] = None,
) -> Tuple[np.ndarray, np.ndarray, float]:
    """RANSAC 拟合平面，返回 (质心, 单位法向, 内点比例)。

    法向统一朝向相机（-z 方向），避免同一平面出现两个朝向。
    preferred_normal 用来在多个面积接近的平面里偏向正对相机的那一个：
    方块的侧面和顶面面积常常差不多，不偏置就可能拟到侧面，
    尺寸和抓取点会跟着跑偏。
    """
    pts = np.asarray(points, dtype=np.float64)
    n = len(pts)
    rng = rng or np.random.default_rng(0)

    if n < 3:
        centroid = pts.mean(axis=0) if n else np.zeros(3)
        return centroid, np.array([0.0, 0.0, -1.0]), 0.0

    iters = int(iterations)
    idx = np.stack(
        [rng.choice(n, size=3, replace=False) for _ in range(iters)],
        axis=0,
    )
    p0, p1, p2 = pts[idx[:, 0]], pts[idx[:, 1]], pts[idx[:, 2]]
    normals = np.cross(p1 - p0, p2 - p0)
    lengths = np.linalg.norm(normals, axis=1)
    keep = lengths > 1e-9
    if not np.any(keep):
        return pts.mean(axis=0), np.array([0.0, 0.0, -1.0]), 0.0

    normals = normals[keep] / lengths[keep, None]
    flip = normals[:, 2] > 0
    normals[flip] *= -1.0
    p0 = p0[keep]

    # dist[i, j] = |(pts[j] - p0[i]) · normals[i]|，一次算完所有采样
    diff = pts[None, :, :] - p0[:, None, :]  # (iters, n, 3)
    dist = np.abs(np.sum(diff * normals[:, None, :], axis=2))  # (iters, n)
    inlier_counts = (dist < threshold).sum(axis=1)

    if preferred_normal is not None:
        pref = np.asarray(preferred_normal, dtype=np.float64)
        pref = pref / max(np.linalg.norm(pref), 1e-9)
        # 正对相机的平面得分更高，权重随夹角平滑变化
        alignment = np.abs(normals @ pref)
        score = inlier_counts * (0.5 + 0.5 * alignment)
    else:
        score = inlier_counts.astype(np.float64)

    best = int(np.argmax(score))

    normal = normals[best]
    d = np.abs((pts - p0[best]) @ normal)
    mask = d < threshold
    if np.count_nonzero(mask) >= 3:
        inlier_pts = pts[mask]
        centroid = inlier_pts.mean(axis=0)
        centered = inlier_pts - centroid
        _, _, vt = np.linalg.svd(centered, full_matrices=False)
        normal = vt[-1]
        normal /= np.linalg.norm(normal)
        if normal[2] > 0:
            normal = -normal
        inlier_ratio = float(np.count_nonzero(mask)) / n
    else:
        centroid = p0[best]
        inlier_ratio = float(inlier_counts[best]) / n

    return centroid, normal, inlier_ratio


def plane_basis(normal: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """给定法向，构造平面内与相机图像坐标对齐的两个正交基。

    u 取相机 x 轴在平面内的投影，v 取相机 y 轴方向。
    这样平面内坐标与像素坐标同向，解出来的 yaw 可以直接和图像里的旋转对上；
    否则基向量会引入一个 90° 偏移加一次镜像，角度误差看起来像 2 倍关系。
    """
    n = np.asarray(normal, dtype=np.float64)
    ref = np.array([1.0, 0.0, 0.0])
    u = ref - (ref @ n) * n
    if np.linalg.norm(u) < 1e-6:
        ref = np.array([0.0, 1.0, 0.0])
        u = ref - (ref @ n) * n
    u = u / np.linalg.norm(u)

    v = np.cross(n, u)
    if v[1] < 0:  # 与相机 y 轴同向，保证与图像坐标一致
        v = -v
    return u, v


def _min_area_angle(coords: np.ndarray) -> float:
    """最小面积外接矩形的边方向，0.5° 步长搜索。"""
    best_angle, best_area = 0.0, float("inf")
    for step in range(360):
        t = np.deg2rad(step * 0.5)
        c, s = np.cos(t), np.sin(t)
        x = coords[:, 0] * c + coords[:, 1] * s
        y = -coords[:, 0] * s + coords[:, 1] * c
        area = float((x.max() - x.min()) * (y.max() - y.min()))
        if area < best_area:
            best_area, best_angle = area, float(t)
    return best_angle


def principal_yaw(points: np.ndarray, normal: np.ndarray) -> float:
    """求方块在平面内的朝向。

    分两种情况处理：
    - 明显长方形：用 PCA 主轴，特征值差距大，方向稳定。
    - 近似正方形：两个主轴特征值几乎相等，PCA 解不稳定，改用最小外接矩形的
      边方向。正方形本身存在 90° 对称歧义，由上层按 90° 周期折叠。
    """
    u, v = plane_basis(normal)
    centered = points - points.mean(axis=0)
    coords = np.stack([centered @ u, centered @ v], axis=1)
    if len(coords) < 3:
        return 0.0

    cov = coords.T @ coords / len(coords)
    evals, evecs = np.linalg.eigh(cov)
    elongation = float(np.sqrt(max(evals[-1], 0.0) / max(evals[0], 1e-12)))

    if elongation > 1.25:
        main = evecs[:, int(np.argmax(evals))]
        return float(np.arctan2(main[1], main[0]))

    return _min_area_angle(coords)


@dataclass
class PoseEstimate:
    centroid: Vec3
    normal: Vec3
    yaw: float
    inlier_ratio: float
    extent: Vec3  # 沿平面基的两个展布 + 厚度


def estimate_pose(points: np.ndarray, *, ransac_threshold: float = 0.004) -> PoseEstimate:
    """对单个方块的点云做位姿解算。

    尺寸与朝向只用顶面内点计算：把侧面点算进来会让展布偏大，
    抓取开口随之虚高，实际下爪时夹不住。
    """
    pts = np.asarray(points, dtype=np.float64)
    centroid, normal, ratio = fit_plane_ransac(pts, threshold=ransac_threshold, preferred_normal=(0.0, 0.0, -1.0))

    dist = np.abs((pts - centroid) @ normal)
    inliers = pts[dist < ransac_threshold]
    if len(inliers) < 8:
        inliers = pts

    u, v = plane_basis(normal)
    centered = inliers - inliers.mean(axis=0)
    coords = np.stack([centered @ u, centered @ v], axis=1)

    yaw = principal_yaw(inliers, normal)

    # 尺寸必须在方块自身的坐标系里量。旋转后的方块在基向量方向上的投影会展宽，
    # 直接按基向量算会把 50mm 的方块量成 70mm，抓取开口跟着虚高。
    c, s = np.cos(yaw), np.sin(yaw)
    xr = coords[:, 0] * c + coords[:, 1] * s
    yr = -coords[:, 0] * s + coords[:, 1] * c
    extent = (
        float(xr.max() - xr.min()) if len(xr) else 0.0,
        float(yr.max() - yr.min()) if len(yr) else 0.0,
        float(np.ptp(centered @ normal)) if len(centered) else 0.0,
    )
    return PoseEstimate(
        centroid=(float(centroid[0]), float(centroid[1]), float(centroid[2])),
        normal=(float(normal[0]), float(normal[1]), float(normal[2])),
        yaw=yaw,
        inlier_ratio=float(ratio),
        extent=extent,
    )
