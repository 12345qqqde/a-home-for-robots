"""离线整链路：不接相机、不接机械臂，把算法从头跑到尾。

用途有两个：
1. 开发机上验证算法链路（合成数据带反光空洞和噪声）。
2. 改动 core/ 之后做回归，确认没有把已调好的环节改坏。

运行：python -m robot_vision.sim.pipeline
"""
from __future__ import annotations

import argparse
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from ..core.confidence import Cascade, Policy
from ..core.depth_fusion import fuse_depth
from ..core.grasp import GraspConfig, analytic_grasps, rank_by_reach, select_target
from ..core.state_machine import Event, MissionMachine, State
from ..core.block_pose import deproject, estimate_pose, euclidean_cluster, remove_outliers, voxel_downsample
from ..core.types import BBox, Block
from .synthetic import SyntheticBlock, SyntheticScene, make_scene


@dataclass
class PipelineReport:
    scene_stats: Dict[str, Any]
    detections: List[Dict[str, Any]]
    fusion: Dict[str, Any]
    grasp: Optional[Dict[str, Any]]
    state_trace: List[str]
    success: bool
    errors: List[str] = field(default_factory=list)


def _color_masks(color: np.ndarray, targets: List[tuple]) -> List[np.ndarray]:
    """按颜色做粗分割，替代真实检测器。仅用于离线验证链路。"""
    out: List[np.ndarray] = []
    img = color.astype(np.float32)
    for rgb in targets:
        diff = img - np.asarray(rgb, dtype=np.float32)
        dist = np.sqrt(np.sum(diff * diff, axis=2))
        out.append(dist < 55.0)
    return out


def _largest_cluster(points: np.ndarray, tolerance: float = 0.02) -> np.ndarray:
    pts = voxel_downsample(points, voxel=0.002)
    pts = remove_outliers(pts, k=8, std_ratio=2.0)
    clusters = euclidean_cluster(pts, eps=tolerance, min_points=20)
    if not clusters:
        return pts
    return max(clusters, key=len)


def run(
    scene: Optional[SyntheticScene] = None,
    *,
    seed: int = 7,
    verbose: bool = True,
) -> PipelineReport:
    t0 = time.perf_counter()
    scene = scene or make_scene(seed=seed)
    fx, fy, cx, cy = scene.intrinsics

    # 1) 深度融合：原生深度有洞，学习重建补洞
    fusion = fuse_depth(scene.depth, scene.depth_learned, consistency_threshold=0.02)
    fusion_stats = {
        "hole_before": float(np.count_nonzero(~np.isfinite(scene.depth))) / scene.depth.size,
        "hole_after": fusion.hole_fraction,
        "learned_share": fusion.learned_fraction,
        "native_share": fusion.native_fraction,
    }

    # 2) 检测（离线用颜色替代 YOLO）
    targets = [b.color for b in scene.ground_truth]
    masks = _color_masks(scene.color, targets)
    detections: List[Block] = []
    det_records: List[Dict[str, Any]] = []

    for idx, mask in enumerate(masks):
        area = int(np.count_nonzero(mask))
        if area < 400:
            continue

        ys, xs = np.nonzero(mask)
        bbox = BBox(float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))

        # 掩膜内有效深度比例 = 可见度
        valid = np.isfinite(fusion.depth) & mask
        visibility = float(np.count_nonzero(valid)) / max(area, 1)

        pts = deproject(fusion.depth, scene.intrinsics, mask=mask, stride=2)
        if len(pts) < 50:
            continue
        cluster = _largest_cluster(pts)
        if len(cluster) < 30:
            continue

        pose = estimate_pose(cluster)
        gt = scene.ground_truth[idx] if idx < len(scene.ground_truth) else None
        class_name = gt.class_name if gt else f"class_{idx}"

        block = Block(
            id=f"blk_{idx}",
            class_id=idx,
            class_name=class_name,
            bbox=bbox,
            confidence=0.6 + 0.4 * visibility,
            centroid=pose.centroid,
            size=(pose.extent[0], pose.extent[1], pose.extent[2]),
            yaw=pose.yaw,
            graspable=visibility >= 0.6,
            visibility=visibility,
            stamp=time.time(),
        )
        detections.append(block)

        record: Dict[str, Any] = {
            "id": block.id,
            "class": block.class_name,
            "visibility": round(visibility, 3),
            "confidence": round(block.confidence, 3),
            "centroid_m": tuple(round(c, 4) for c in pose.centroid),
        }
        if gt is not None:
            err = np.asarray(pose.centroid) - np.asarray(gt.center)
            record["gt_error_mm"] = round(float(np.linalg.norm(err)) * 1000.0, 2)
            # 近似正方形时主轴存在 90° 对称歧义，误差按 90° 周期折叠
            e0, e1 = pose.extent[0], pose.extent[1]
            aspect = min(e0, e1) / max(e0, e1) if max(e0, e1) > 1e-9 else 1.0
            period = np.pi / 2 if aspect > 0.8 else np.pi
            yaw_err = abs(float(((pose.yaw - gt.yaw + period / 2) % period) - period / 2))
            record["yaw_error_deg"] = round(float(np.degrees(yaw_err)), 1)
        det_records.append(record)

    # 3) 抓取生成
    cfg = GraspConfig()
    target = select_target(detections, target_class=None)
    chosen: Optional[Dict[str, Any]] = None
    if target is not None:
        grasps = analytic_grasps(target, cfg)
        grasps = rank_by_reach(grasps, reach_limit=cfg.reach_limit)
        if grasps:
            g = grasps[0]
            chosen = {
                "tag": g.tag,
                "width_mm": round(g.width * 1000.0, 1),
                "score": round(g.score, 3),
                "approach": g.approach,
            }

    # 4) 状态机走一遍完整流程，验证迁移表没有断点
    sm = MissionMachine()
    trace: List[str] = []

    def step(event: Event, msg: str = "") -> None:
        before = sm.state
        nxt = sm.transition(event, msg)
        if nxt is not None:
            trace.append(f"{before.value} --{event.value}--> {nxt.value}")
        else:
            trace.append(f"[阻断] {before.value} + {event.value}: {sm.message}")

    step(Event.START, "收到启动指令")
    step(Event.AUTHORIZED, "人员核验通过")
    step(Event.BLOCK_FOUND if detections else Event.NO_BLOCK, f"检测到 {len(detections)} 个方块")
    step(Event.GRASP_SELECTED if chosen else Event.NO_GRASP, "已选定抓取")
    step(Event.REACHED, "到达预抓取位")
    step(Event.GRASP_CLOSED, "夹爪闭合")
    step(Event.HOLD_CONFIRMED, "视觉复核确认夹住")
    step(Event.PLACED, "已放置")

    success = sm.state is State.DONE and chosen is not None

    report = PipelineReport(
        scene_stats={
            "blocks_gt": len(scene.ground_truth),
            "image": f"{scene.color.shape[1]}x{scene.color.shape[0]}",
            "table_depth_m": 0.62,
        },
        detections=det_records,
        fusion={k: round(v, 4) for k, v in fusion_stats.items()},
        grasp=chosen,
        state_trace=trace,
        success=success,
    )

    if verbose:
        _print(report, elapsed=time.perf_counter() - t0)

    return report


def _print(report: PipelineReport, *, elapsed: float) -> None:
    print("=" * 62)
    print("robot_vision 离线链路")
    print("=" * 62)
    print(f"场景      : {report.scene_stats['image']}，地面真值 {report.scene_stats['blocks_gt']} 个方块")
    print(
        "深度融合  : 空洞率 {:.2%} → {:.2%}，重建通道占比 {:.2%}".format(
            report.fusion["hole_before"], report.fusion["hole_after"], report.fusion["learned_share"]
        )
    )
    print(f"检测      : {len(report.detections)} 个")
    for d in report.detections:
        gt = f"，定位误差 {d['gt_error_mm']} mm，朝向误差 {d['yaw_error_deg']}°" if "gt_error_mm" in d else ""
        print(f"  - {d['class']:<6} 可见度 {d['visibility']:.2f} 置信度 {d['confidence']:.2f}{gt}")

    if report.grasp:
        print(f"抓取      : {report.grasp['tag']} 侧，开口 {report.grasp['width_mm']} mm，评分 {report.grasp['score']:.3f}")
    else:
        print("抓取      : 无可行候选")

    print("状态机    : " + " | ".join(report.state_trace))
    print(f"结果      : {'通过' if report.success else '未通过'}，耗时 {elapsed * 1000:.1f} ms")
    print("=" * 62)


def main() -> int:
    parser = argparse.ArgumentParser(description="robot_vision 离线链路")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    report = run(seed=args.seed, verbose=not args.quiet)
    return 0 if report.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
