"""真机端到端实测：用 Gemini 335 的真实深度跑 core/ 的全部算法。

与 sim/pipeline.py 的关系：
  算法步骤完全一致（融合 → 检测 → 聚类 → 位姿 → 抓取 → 状态机），
  只把合成场景换成真机帧。core/ 一行不改。

真机上没有地面真值，所以精度用两种方式衡量：
  1. 静态场景重复性：同一个方块连续多帧解算，看位姿散布（标准差）
  2. 已知尺寸比对：把解出的方块边长和卡尺量出的真实尺寸比
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from ..core.block_pose import (
    deproject,
    estimate_pose,
    euclidean_cluster,
    fit_plane_ransac,
    remove_outliers,
    voxel_downsample,
)
from ..core.depth_fusion import TemporalFilter, fuse_depth
from ..core.grasp import GraspConfig, analytic_grasps, rank_by_reach, select_target
from ..core.state_machine import Event, MissionMachine, State
from ..core.types import BBox, Block

Vec3 = Tuple[float, float, float]

# 空间抽稀网格边长。可见度的期望点数要按它算，见 solve_frame。
_SUBSAMPLE_CELL = 0.004

# 当前帧的桌面参考（质心、法向），供 _keep_topmost 算高度。
# 用模块级变量而不是参数传递，避免改动 core 的函数签名。
_TABLE_REF: List = [None, None]


# ---------------------------------------------------------------- 数据结构


@dataclass
class BlockObservation:
    """单个方块在多帧上的一次解算结果。"""

    frame_index: int
    centroid: Vec3
    normal: Vec3
    yaw: float
    size: Tuple[float, float, float]
    inlier_ratio: float
    visibility: float
    n_points: int
    bbox: Tuple[float, float, float, float]


@dataclass
class TrackSummary:
    """一条轨迹（同一物体跨帧）的统计。"""

    track_id: int
    n_frames: int
    centroid_mean: Vec3
    centroid_std_mm: Vec3
    centroid_spread_mm: float  # 三轴标准差的合成
    yaw_std_deg: float
    size_mean_mm: Tuple[float, float, float]
    size_std_mm: Tuple[float, float, float]
    inlier_mean: float
    visibility_mean: float
    depth_mean_m: float


@dataclass
class RealReport:
    device: Dict[str, Any]
    stream: Dict[str, Any]
    frames: int
    fusion: Dict[str, Any]
    tracks: List[TrackSummary]
    grasp: Optional[Dict[str, Any]]
    state_trace: List[str]
    timing_ms: Dict[str, float]
    success: bool
    notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------- 桌面与物体分割


def _grid_outlier_filter(points: np.ndarray, cell: float = 0.006, min_neighbors: int = 3) -> np.ndarray:
    """网格化的稀疏点剔除，不抽样、不丢结构。

    不用 core.remove_outliers：它在 n > 2500 时随机抽样 2500 点算 kNN，
    被抽掉的点既不评估也不返回。真机上 5 万点抽完只剩 2400 点，
    50mm 方块的顶面只分到 12-22 个点（聚类阈值 40），物体直接消失。
    这里的做法是按 6mm 网格统计每格的邻居数，
    孤立的格（飞点、深度噪声）剔除，稠密的结构全部保留。
    """
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) == 0:
        return pts
    keys = np.floor(pts / max(cell, 1e-6)).astype(np.int64)
    _, inv, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    return pts[counts[inv] >= min_neighbors]


def _spatial_subsample(points: np.ndarray, max_points: int, cell: float = _SUBSAMPLE_CELL) -> np.ndarray:
    """按空间网格均匀抽稀到 max_points 以内，保留几何结构。

    不用 core.voxel_downsample 压点数：那个函数按固定体素取均值，
    要把 5 万点压到 2500 以下，体素得放大到 24mm，
    50mm 的方块只剩 2x2 个体素，顶面被抹平，位姿无从解算。

    这里先按 4mm 网格取每格一个代表点（保留方块顶面的平面结构），
    点数仍超限时再按格均匀抽，而不是加大体素。
    """
    pts = np.asarray(points, dtype=np.float64)
    if len(pts) <= max_points:
        return pts
    keys = np.floor(pts / max(cell, 1e-6)).astype(np.int64)
    _, first = np.unique(keys, axis=0, return_index=True)
    picked = pts[np.sort(first)]
    if len(picked) <= max_points:
        return picked
    step = int(np.ceil(len(picked) / max_points))
    return picked[::step]


def segment_table_and_objects(
    depth: np.ndarray,
    intrinsics: Tuple[float, float, float, float],
    *,
    stride: int = 2,
    voxel: float = 0.003,
    max_points: int = 40000,
    plane_threshold: float = 0.006,
    plane_iterations: int = 300,
    object_height_range: Tuple[float, float] = (0.012, 0.120),
    cluster_eps: float = 0.012,
    cluster_min_points: int = 40,
    group_cell: float = 0.045,
    rng: Optional[np.random.Generator] = None,
) -> Tuple[Optional[np.ndarray], List[np.ndarray], Dict[str, Any]]:
    """RANSAC 找桌面，再按高度把桌面以上的点聚成物体。

    返回 (桌面法向, 物体点云列表, 诊断信息)。
    不用颜色做分割：真机光照和材质变化大，颜色阈值不可靠。
    """
    pts = deproject(depth, intrinsics, stride=stride)
    if len(pts) < 200:
        return None, [], {"reason": "有效点不足", "n_points": len(pts)}

    n_raw = len(pts)
    pts = _spatial_subsample(pts, max_points)
    pts = _grid_outlier_filter(pts)
    if len(pts) < 200:
        return None, [], {"reason": "离群剔除后点不足", "n_points": len(pts)}
    diag_voxel = float(voxel)

    centroid, normal, ratio = fit_plane_ransac(
        pts,
        threshold=plane_threshold,
        iterations=plane_iterations,
        rng=rng or np.random.default_rng(0),
        preferred_normal=(0.0, 0.0, -1.0),
    )
    if ratio < 0.25:
        return None, [], {"reason": f"桌面拟合内点率过低 {ratio:.2f}", "inlier_ratio": ratio}

    # 沿法向（朝相机）量高度：>0 是在桌面上方
    height = (pts - centroid) @ normal
    lo, hi = object_height_range
    obj_mask = (height > lo) & (height < hi)
    obj_pts = pts[obj_mask]

    diag: Dict[str, Any] = {
        "table_inlier_ratio": round(float(ratio), 4),
        "table_normal": tuple(round(float(v), 4) for v in normal),
        "table_centroid_m": tuple(round(float(v), 4) for v in centroid),
        "n_points_raw": int(n_raw),
        "n_points_used": int(len(pts)),
        "n_points_above": int(len(obj_pts)),
        "height_p99_mm": round(float(np.percentile(height, 99)) * 1000.0, 1),
    }
    if len(obj_pts) < cluster_min_points:
        return normal, [], diag

    clusters = euclidean_cluster(obj_pts, eps=cluster_eps, min_points=cluster_min_points)
    clusters = [c for c in clusters if len(c) >= cluster_min_points]
    clusters.sort(key=len, reverse=True)
    diag["n_clusters_raw"] = len(clusters)

    # 丢弃侧面碎片。
    # 方块的顶面和侧面在点云里是断开的两片，侧面单独成簇后会被当成另一个物体
    # （实测 3 个方块解出 6 条轨迹，多出来的尺寸是 53x43、73x49 这种不存在的组合）。
    #
    # 判据用"相对高度"而不是法向朝向：侧面在合成数据里是常量深度平面，
    # 拟合出的法向同样正对相机，按朝向过滤会全部漏掉（实测丢弃数为 0）。
    # 真正区分两者的是高度——顶面是物体最高的一层，侧面碎片在更低处，
    # 且比同位置的真顶面低一个方块高度量级。
    #
    # 做法：水平包围盒重叠的簇归为同一物体，同一物体里只保留最高的那个簇。
    _TABLE_REF[0] = centroid
    _TABLE_REF[1] = normal
    kept, n_side = _keep_topmost(clusters, height, pts, obj_mask, group_cell=group_cell)
    diag["n_side_clusters"] = n_side
    kept.sort(key=len, reverse=True)
    diag["n_clusters"] = len(kept)
    return normal, kept, diag


def _keep_topmost(
    clusters: List[np.ndarray],
    height: np.ndarray,
    pts: np.ndarray,
    obj_mask: np.ndarray,
    group_cell: float,
) -> Tuple[List[np.ndarray], int]:
    """丢弃侧面碎片：同一水平位置只保留最高的簇（顶面）。

    侧面碎片与真顶面的水平距离在方块边长量级（30-60mm），
    高度则低一个方块高度（实测真顶面 40-54mm，侧面碎片 17-24mm）。
    分组用"水平包围盒是否重叠"而不是固定网格——固定网格会把
    相邻方块分进同一组（间隙 9mm 时更糟），只保留最高的一个就丢真方块。
    """
    if len(clusters) <= 1:
        return clusters, 0

    info = []
    for c in clusters:
        hh = (c - _TABLE_REF[0]) @ _TABLE_REF[1] if _TABLE_REF[0] is not None else None
        info.append(
            {
                "c": c,
                "h": float(np.median(hh)) if hh is not None else float(np.median(c[:, 2])),
                "box": (
                    float(c[:, 0].min()), float(c[:, 0].max()),
                    float(c[:, 1].min()), float(c[:, 1].max()),
                ),
            }
        )

    def overlaps(a, b) -> bool:
        return not (a[1] < b[0] or b[1] < a[0] or a[3] < b[2] or b[3] < a[2])

    # 并查集：水平包围盒有重叠的簇归为同一物体
    parent = list(range(len(info)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(info)):
        for j in range(i + 1, len(info)):
            if overlaps(info[i]["box"], info[j]["box"]):
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri

    groups: dict = {}
    for i, item in enumerate(info):
        groups.setdefault(find(i), []).append(item)

    kept: List[np.ndarray] = []
    n_dropped = 0
    for members in groups.values():
        if len(members) == 1:
            kept.append(members[0]["c"])
            continue
        # 高度最大的是顶面（h 沿朝相机的法向量，值越大越靠上）
        members.sort(key=lambda m: m["h"], reverse=True)
        kept.append(members[0]["c"])
        n_dropped += len(members) - 1
    return kept, n_dropped


def _bbox_from_points(points: np.ndarray, depth: np.ndarray, intrinsics) -> Tuple[float, float, float, float]:
    """把点云投回像素，取外接框（仅用于可见度估计和记录）。"""
    fx, fy, cx, cy = intrinsics
    z = np.maximum(points[:, 2], 1e-6)
    u = points[:, 0] * fx / z + cx
    v = points[:, 1] * fy / z + cy
    h, w = depth.shape
    u = np.clip(u, 0, w - 1)
    v = np.clip(v, 0, h - 1)
    return (float(u.min()), float(v.min()), float(u.max()), float(v.max()))


# ---------------------------------------------------------------- 单帧解算


def solve_frame(
    depth: np.ndarray,
    intrinsics: Tuple[float, float, float, float],
    *,
    frame_index: int = 0,
    ransac_threshold: float = 0.004,
    stride: int = 2,
    max_objects: int = 6,
    rng: Optional[np.random.Generator] = None,
) -> Tuple[List[BlockObservation], Dict[str, Any]]:
    """单帧：分割 → 逐物体位姿解算。"""
    normal, clusters, diag = segment_table_and_objects(depth, intrinsics, stride=stride, rng=rng)
    out: List[BlockObservation] = []
    if normal is None:
        return out, diag

    for cluster in clusters[:max_objects]:
        if len(cluster) < 40:
            continue
        pose = estimate_pose(cluster, ransac_threshold=ransac_threshold)
        bbox = _bbox_from_points(cluster, depth, intrinsics)

        # 可见度：物体表面自身的完整度，不是"占外接框的比例"。
        # 期望点数按抽稀网格算：顶面像素面积 / stride^2 是原始点数，
        # 但点云已经过 _spatial_subsample 按 cell 网格取每格一点，
        # 所以期望值是 顶面面积 / cell^2（cell 远大于像素间距时这是主导项）。
        # 不用"聚类点数 / 外接框有效像素"——外接框会框进侧面和背景，
        # 真机上这个比值天然只有 0.2-0.4，会把所有方块误判成遮挡。
        e0, e1 = pose.extent[0], pose.extent[1]
        fx, fy = intrinsics[0], intrinsics[1]
        z = max(float(pose.centroid[2]), 1e-6)
        cell = _SUBSAMPLE_CELL
        expected_px = (e0 * fx / z) * (e1 * fy / z) / max(stride * stride, 1)
        expected_grid = (e0 * e1) / max(cell * cell, 1e-12)
        expected = min(expected_px, expected_grid)
        visibility = float(np.clip(len(cluster) / max(expected, 1.0), 0.0, 1.0))

        out.append(
            BlockObservation(
                frame_index=frame_index,
                centroid=pose.centroid,
                normal=pose.normal,
                yaw=pose.yaw,
                size=pose.extent,
                inlier_ratio=pose.inlier_ratio,
                visibility=visibility,
                n_points=int(len(cluster)),
                bbox=bbox,
            )
        )
    return out, diag


# ---------------------------------------------------------------- 跨帧关联


def associate_tracks(
    per_frame: Sequence[List[BlockObservation]],
    *,
    max_jump_m: float = 0.03,
) -> List[List[BlockObservation]]:
    """按质心距离做最近邻关联，把多帧的观测串成轨迹。

    max_jump_m 取 30mm：静态场景下同一物体的帧间位移远小于此，
    而相邻方块的间距通常大于 40mm。
    """
    tracks: List[List[BlockObservation]] = []
    centers: List[np.ndarray] = []

    for obs_list in per_frame:
        used = set()
        for obs in obs_list:
            c = np.asarray(obs.centroid, dtype=np.float64)
            best, best_d = -1, float("inf")
            for i, tc in enumerate(centers):
                if i in used:
                    continue
                d = float(np.linalg.norm(c - tc))
                if d < best_d:
                    best, best_d = i, d
            if best >= 0 and best_d <= max_jump_m:
                tracks[best].append(obs)
                centers[best] = np.mean([np.asarray(o.centroid) for o in tracks[best]], axis=0)
                used.add(best)
            else:
                tracks.append([obs])
                centers.append(c)
                used.add(len(tracks) - 1)

    return [t for t in tracks if len(t) >= 3]


def summarize_track(track: Sequence[BlockObservation], track_id: int) -> TrackSummary:
    cs = np.array([o.centroid for o in track], dtype=np.float64)
    yaws = np.array([o.yaw for o in track], dtype=np.float64)
    sizes = np.array([o.size for o in track], dtype=np.float64)

    # yaw 是周期量，直接算标准差会被 2π 跳变污染；按圆周统计
    yaw_mean = float(np.arctan2(np.sin(yaws).mean(), np.cos(yaws).mean()))
    dy = np.angle(np.exp(1j * (yaws - yaw_mean)))
    # 方块有 90° 对称歧义，折叠后再算
    dy = np.angle(np.exp(1j * dy * 4)) / 4.0

    c_std = cs.std(axis=0) * 1000.0
    return TrackSummary(
        track_id=track_id,
        n_frames=len(track),
        centroid_mean=tuple(float(v) for v in cs.mean(axis=0)),
        centroid_std_mm=tuple(float(v) for v in c_std),
        centroid_spread_mm=float(np.linalg.norm(c_std)),
        yaw_std_deg=float(np.degrees(dy.std())),
        size_mean_mm=tuple(float(v) * 1000.0 for v in sizes.mean(axis=0)),
        size_std_mm=tuple(float(v) * 1000.0 for v in sizes.std(axis=0)),
        inlier_mean=float(np.mean([o.inlier_ratio for o in track])),
        visibility_mean=float(np.mean([o.visibility for o in track])),
        depth_mean_m=float(cs[:, 2].mean()),
    )


# ---------------------------------------------------------------- 主流程


def run(
    frames,
    *,
    use_temporal: bool = True,
    temporal_alpha: float = 0.30,
    temporal_persistence: int = 3,
    consistency_threshold: float = 0.02,
    ransac_threshold: float = 0.004,
    known_size_mm: Optional[Tuple[float, float]] = None,
    device_info: Optional[Dict[str, Any]] = None,
    stream_info: Optional[Dict[str, Any]] = None,
    verbose: bool = True,
) -> RealReport:
    """对一批真机帧跑完整链路并汇总。

    frames: OrbbecSource.read_many() 的输出，或任何带 depth/intrinsics/index 的对象。
    """
    notes: List[str] = []
    timing: Dict[str, float] = {}
    if not frames:
        raise ValueError("没有输入帧")

    intrinsics = frames[0].intrinsics
    tf = TemporalFilter(alpha=temporal_alpha, persistence=temporal_persistence)

    per_frame: List[List[BlockObservation]] = []
    diags: List[Dict[str, Any]] = []
    hole_before: List[float] = []
    hole_after: List[float] = []

    t_all = time.perf_counter()
    for f in frames:
        depth = f.depth
        hole_before.append(float(np.count_nonzero(~np.isfinite(depth))) / depth.size)

        t0 = time.perf_counter()
        # 没有学习重建通道时，原生深度直通；TemporalFilter 负责补短暂空洞
        fused = fuse_depth(depth, np.full_like(depth, np.nan), consistency_threshold=consistency_threshold)
        if use_temporal:
            smoothed = tf.apply(fused.depth)
        else:
            smoothed = fused.depth
        timing["fusion"] = timing.get("fusion", 0.0) + (time.perf_counter() - t0) * 1000.0

        hole_after.append(float(np.count_nonzero(~np.isfinite(smoothed))) / smoothed.size)

        t0 = time.perf_counter()
        obs, diag = solve_frame(
            smoothed,
            intrinsics,
            frame_index=f.index,
            ransac_threshold=ransac_threshold,
            rng=np.random.default_rng(f.index),
        )
        timing["solve"] = timing.get("solve", 0.0) + (time.perf_counter() - t0) * 1000.0
        per_frame.append(obs)
        diags.append(diag)

    timing["total"] = (time.perf_counter() - t_all) * 1000.0
    n = len(frames)
    timing = {k: round(v / n, 2) for k, v in timing.items()}

    tracks_raw = associate_tracks(per_frame)
    tracks = [summarize_track(t, i) for i, t in enumerate(tracks_raw)]

    # 用出现帧数最多、散布最小的轨迹作为目标
    chosen: Optional[Dict[str, Any]] = None
    state_trace: List[str] = []
    if tracks:
        best = max(tracks, key=lambda t: (t.n_frames, -t.centroid_spread_mm))
        block = Block(
            id=f"trk_{best.track_id}",
            class_id=0,
            class_name="block",
            bbox=BBox(0.0, 0.0, 0.0, 0.0),
            confidence=float(np.clip(0.5 + 0.5 * best.inlier_mean, 0.0, 1.0)),
            centroid=best.centroid_mean,
            size=tuple(v / 1000.0 for v in best.size_mean_mm),
            yaw=0.0,
            graspable=best.visibility_mean >= 0.6,
            visibility=best.visibility_mean,
            stamp=time.time(),
        )
        cfg = GraspConfig()
        grasps = analytic_grasps(block, cfg)
        grasps = rank_by_reach(grasps, reach_limit=cfg.reach_limit)
        if grasps:
            g = grasps[0]
            chosen = {
                "track": best.track_id,
                "tag": g.tag,
                "width_mm": round(g.width * 1000.0, 1),
                "score": round(g.score, 3),
                "position_m": tuple(round(v, 4) for v in g.position),
            }

    # 状态机走一遍，确认真机数据不会在迁移表上卡住
    sm = MissionMachine()

    def step(event: Event, msg: str = "") -> None:
        before = sm.state
        nxt = sm.transition(event, msg)
        state_trace.append(
            f"{before.value} --{event.value}--> {nxt.value}" if nxt is not None
            else f"[阻断] {before.value} + {event.value}: {sm.message}"
        )

    step(Event.START, "真机测试启动")
    step(Event.AUTHORIZED, "跳过人员核验（视觉测试）")
    step(Event.BLOCK_FOUND if tracks else Event.NO_BLOCK, f"稳定轨迹 {len(tracks)} 条")
    step(Event.GRASP_SELECTED if chosen else Event.NO_GRASP, "已选定抓取")
    step(Event.REACHED, "到达预抓取位")
    step(Event.GRASP_CLOSED, "夹爪闭合")
    step(Event.HOLD_CONFIRMED, "视觉复核确认夹住")
    step(Event.PLACED, "已放置")

    success = sm.state is State.DONE and chosen is not None

    # 已知尺寸比对
    if known_size_mm and tracks:
        best = max(tracks, key=lambda t: t.n_frames)
        est = sorted(best.size_mean_mm[:2])
        real = sorted(known_size_mm)
        chosen = chosen or {}
        chosen["size_check"] = {
            "known_mm": tuple(round(v, 1) for v in real),
            "measured_mm": tuple(round(v, 1) for v in est),
            "error_mm": tuple(round(e - r, 2) for e, r in zip(est, real)),
            "error_pct": tuple(round(100.0 * (e - r) / max(r, 1e-6), 1) for e, r in zip(est, real)),
        }

    if not tracks:
        notes.append("未解出稳定轨迹：视野内可能没有桌面或高度 12–120mm 的物体")
    if np.mean(hole_before) > 0.08:
        notes.append(f"原生空洞率 {np.mean(hole_before):.1%} 偏高，视野含大面积远景或边缘")

    report = RealReport(
        device=device_info or {},
        stream=stream_info or {},
        frames=n,
        fusion={
            "hole_before": round(float(np.mean(hole_before)), 4),
            "hole_after": round(float(np.mean(hole_after)), 4),
            "hole_min": round(float(np.min(hole_before)), 4),
            "hole_max": round(float(np.max(hole_before)), 4),
            "temporal": use_temporal,
        },
        tracks=tracks,
        grasp=chosen,
        state_trace=state_trace,
        timing_ms=timing,
        success=success,
        notes=notes,
    )

    if verbose:
        _print(report, diags[0] if diags else {})
    return report


def _print(report: RealReport, diag: Dict[str, Any]) -> None:
    print("=" * 70)
    print("robot_vision 真机实测（Orbbec Gemini 335）")
    print("=" * 70)
    if report.device:
        d = report.device
        print(f"设备      : {d.get('name')}  SN {d.get('serial')}  固件 {d.get('firmware')}  {d.get('connection')}")
    if report.stream:
        s = report.stream
        print(f"流        : 深度 {s.get('depth')}，彩色 {s.get('color')}，对齐 {s.get('align')}")
    print(f"帧数      : {report.frames}")
    print(
        "深度融合  : 空洞率 {:.2%} → {:.2%}（逐帧 {}-{}）".format(
            report.fusion["hole_before"], report.fusion["hole_after"],
            f"{report.fusion['hole_min']:.2%}", f"{report.fusion['hole_max']:.2%}",
        )
    )
    if diag:
        print(
            f"桌面      : 内点率 {diag.get('table_inlier_ratio')}，法向 {diag.get('table_normal')}，"
            f"面上点数 {diag.get('n_points_above')}，最高 {diag.get('height_p99_mm')} mm"
        )
    print(f"稳定轨迹  : {len(report.tracks)} 条")
    for t in report.tracks:
        print(
            f"  - #{t.track_id} 帧数 {t.n_frames}，距离 {t.depth_mean_m:.3f} m\n"
            f"      质心散布 {t.centroid_spread_mm:.2f} mm（三轴 std {tuple(round(v,2) for v in t.centroid_std_mm)}）\n"
            f"      朝向 std {t.yaw_std_deg:.2f}°，尺寸 {tuple(round(v,1) for v in t.size_mean_mm)} mm"
            f"（std {tuple(round(v,2) for v in t.size_std_mm)}）\n"
            f"      内点率 {t.inlier_mean:.3f}，可见度 {t.visibility_mean:.2f}"
        )
    if report.grasp:
        g = report.grasp
        print(f"抓取      : 轨迹 #{g.get('track')}，{g.get('tag')} 侧，开口 {g.get('width_mm')} mm，评分 {g.get('score')}")
        if "size_check" in g:
            sc = g["size_check"]
            print(
                f"尺寸比对  : 真实 {sc['known_mm']} mm → 测得 {sc['measured_mm']} mm，"
                f"误差 {sc['error_mm']} mm（{sc['error_pct']}%）"
            )
    else:
        print("抓取      : 无可行候选")
    print("状态机    : " + " | ".join(report.state_trace))
    print(
        f"耗时      : 融合 {report.timing_ms.get('fusion', 0)} ms + 解算 {report.timing_ms.get('solve', 0)} ms"
        f" = {report.timing_ms.get('total', 0)} ms/帧"
    )
    for note in report.notes:
        print(f"注意      : {note}")
    print(f"结果      : {'通过' if report.success else '未通过'}")
    print("=" * 70)
