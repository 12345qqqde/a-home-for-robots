"""回归评估：跑多个随机场景，统计定位/朝向误差与端到端通过率。

用法：
    python scripts/evaluate.py --seeds 20
改动 core 之后跑一遍，确认没有把已调好的环节改坏。
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "robot_vision"))

from robot_vision.sim.pipeline import run  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--start", type=int, default=1)
    args = parser.parse_args()

    pos_errors, yaw_errors, passes = [], [], 0

    for seed in range(args.start, args.start + args.seeds):
        report = run(seed=seed, verbose=False)
        passes += int(report.success)
        for det in report.detections:
            if "gt_error_mm" in det:
                pos_errors.append(det["gt_error_mm"])
                yaw_errors.append(det["yaw_error_deg"])

    def summarize(values):
        if not values:
            return "n/a"
        return f"中位数 {statistics.median(values):.2f} / 均值 {statistics.mean(values):.2f} / 最大 {max(values):.2f}"

    print(f"场景数 {args.seeds}，通过 {passes}（{passes / args.seeds:.0%}）")
    print(f"定位误差 mm: {summarize(pos_errors)}")
    print(f"朝向误差 ° : {summarize(yaw_errors)}")
    print(f"检测样本数: {len(pos_errors)}")

    # 回归阈值：中位定位误差 5mm、通过率 90%
    ok = passes / args.seeds >= 0.90 and (statistics.median(pos_errors) < 5.0 if pos_errors else False)
    print("回归结果:", "通过" if ok else "未通过")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
