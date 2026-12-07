"""动作执行：把决策里的动作名变成实际运动。

当前是**模拟模式**：只打印动作序列，不驱动硬件。
接上真实关节后，把 `_execute_real` 里的占位换成实际的舵机/电机控制即可，
上层的动作名和时序不用改。

动作定义成「关键帧 + 每帧时长」，方便以后直接映射到关节角度。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

# 动作名 -> [(关键帧名, 到位后停留秒数)]
# 关键帧名对应下面的 JOINT_POSE，真实硬件接入时把角度填进去。
ACTIONS: Dict[str, List[Tuple[str, float]]] = {
    "stand": [("stand", 0.0)],
    "crouch": [("crouch", 0.0)],
    "nod": [("nod_down", 0.18), ("stand", 0.0)],
    "wave": [("arm_up", 0.25), ("arm_wave", 0.25), ("arm_up", 0.25), ("stand", 0.0)],
    "wiggle": [("lean_left", 0.2), ("lean_right", 0.2), ("lean_left", 0.2), ("stand", 0.0)],
}

# 关键帧 -> 关节角度（度）。None 表示该关节不参与。
# 真实机器人接入时按实际自由度改这里。
JOINT_POSE: Dict[str, Dict[str, Optional[float]]] = {
    "stand": {"hip": 0.0, "knee": 0.0, "ankle": 0.0, "neck": 0.0, "arm": 0.0},
    "crouch": {"hip": -55.0, "knee": 95.0, "ankle": -40.0, "neck": 10.0, "arm": 0.0},
    "nod_down": {"hip": 0.0, "knee": 0.0, "ankle": 0.0, "neck": 28.0, "arm": 0.0},
    "arm_up": {"hip": 0.0, "knee": 0.0, "ankle": 0.0, "neck": 0.0, "arm": 120.0},
    "arm_wave": {"hip": 0.0, "knee": 0.0, "ankle": 0.0, "neck": 0.0, "arm": 150.0},
    "lean_left": {"hip": 12.0, "knee": 0.0, "ankle": -12.0, "neck": 8.0, "arm": 0.0},
    "lean_right": {"hip": -12.0, "knee": 0.0, "ankle": 12.0, "neck": -8.0, "arm": 0.0},
}


@dataclass
class MotionConfig:
    simulate: bool = True           # True 只打印，不驱动硬件
    move_time: float = 0.35         # 从上一帧运动到这一帧的时间（秒）
    serial_port: Optional[str] = None
    baudrate: int = 115200


class MotionExecutor:
    """按关键帧序列执行动作。"""

    def __init__(
        self,
        config: Optional[MotionConfig] = None,
        on_pose: Optional[Callable[[str, Dict[str, Optional[float]]], None]] = None,
    ) -> None:
        self.config = config or MotionConfig()
        self.on_pose = on_pose
        self.current_pose = "stand"
        self.busy = False

    # ------------------------------------------------------------------ 对外

    def execute(self, action: str) -> bool:
        """执行一个动作。返回是否真的执行了。"""
        frames = ACTIONS.get(action)
        if not frames:
            print(f"[motion] 未知动作 {action!r}，可用: {sorted(ACTIONS)}", flush=True)
            return False

        self.busy = True
        try:
            for name, hold in frames:
                pose = JOINT_POSE.get(name, {})
                self._move_to(name, pose)
                if hold > 0:
                    time.sleep(hold)
        finally:
            self.busy = False
        return True

    def _move_to(self, name: str, pose: Dict[str, Optional[float]]) -> None:
        self.current_pose = name
        if self.config.simulate:
            # 模拟：打印关节目标值
            desc = " ".join(f"{k}={v}" for k, v in pose.items() if v is not None)
            print(f"[motion] -> {name:<11} {desc}", flush=True)
            time.sleep(self.config.move_time)
        else:
            self._execute_real(name, pose)

        if self.on_pose:
            self.on_pose(name, pose)

    def _execute_real(self, name: str, pose: Dict[str, Optional[float]]) -> None:
        """真实硬件驱动在这里实现。

        典型实现（串口舵机）：
            with serial.Serial(self.config.serial_port, self.config.baudrate) as s:
                for joint, angle in pose.items():
                    if angle is None:
                        continue
                    s.write(pack_servo_cmd(joint, angle))
                time.sleep(self.config.move_time)
        """
        raise NotImplementedError(
            "真实关节驱动未接入。确认机器人构型和关节协议后实现 _execute_real。"
        )


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="动作执行器（模拟）")
    ap.add_argument("action", nargs="?", default=None, help="执行单个动作")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--real", action="store_true", help="尝试驱动真实硬件")
    args = ap.parse_args()

    if args.list:
        print("可用动作:")
        for name, frames in ACTIONS.items():
            seq = " -> ".join(f for f, _ in frames)
            print(f"  {name:<8} {seq}")
        return 0

    ex = MotionExecutor(MotionConfig(simulate=not args.real))
    if args.action:
        ex.execute(args.action)
    else:
        print("依次演示所有动作:", flush=True)
        for name in ACTIONS:
            ex.execute(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
