"""离线决策引擎：完全不用 LLM 也能把任务跑完。

为什么需要：
  现场/热点不在时 LLM 不可达。框架不能因此停摆——Engineer 是"工具循环"，
  循环的决策源可以换：LLM 在就用 LLM，不在就用这个确定性策略。

策略（安全优先，参数全部走 SDK 硬限）：
  1) 充电 / 电量过低 → 不动机身，只播报
  2) 正前方 < 0.45m  → 转向余量更大的一侧（一次 ≤0.5rad）
  3) 0.45–1.00m      → 前进 0.2m
  4) ≥1.00m          → 前进 0.28m
  5) 每走一步写入长期记忆；达到目标距离或步数上限就收尾
  6) 需要返回时用记忆回溯

接口与 LLM 路径一致：返回 {"tool":..., "args":...} 或 {"done": True, ...}
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

STEP_SMALL = 0.20
STEP_NORMAL = 0.28
MIN_FRONT = 0.45
TURN_MAX = 0.50
LOW_BATTERY = 12.0


@dataclass
class OfflineEngine:
    """确定性决策器。"""

    goal: str = ""
    target_distance: float = 0.0      # 目标前进距离（0 表示只观察）
    traveled: float = 0.0
    max_steps: int = 6
    step_idx: int = 0
    history: List[Dict[str, Any]] = field(default_factory=list)
    _turns_since_clear: int = 0
    _said_block: bool = False
    _consecutive_fail: int = 0
    _turn_dir: int = 1
    _nav_target: Optional[Tuple[float, float]] = None
    _nav_sent: bool = False

    # ---------------- 决策 ----------------
    def decide(self, state: Dict[str, Any]) -> Dict[str, Any]:
        # 目标里带坐标 → 直接交给激光雷达导航栈
        if self._nav_target is not None and not self._nav_sent:
            self._nav_sent = True
            return {"tool": "navigate_to",
                    "args": {"x": self._nav_target[0], "y": self._nav_target[1],
                             "world": True, "replans": 3}}
        if self._nav_sent and self._nav_target is not None:
            return {"done": True,
                    "summary": "导航任务已交给 navigate_to（激光雷达建图+A*）"}

        self.step_idx += 1
        if self.step_idx > self.max_steps:
            return {"done": True, "summary": self._summary("步数用尽")}

        charging = bool(state.get("charging"))
        try:
            soc = float(str(state.get("soc_percent") or "100").strip() or 100)
        except ValueError:
            soc = 100.0

        # 1) 充电 / 低电 → 说一次就收尾，不重复刷屏
        if charging or soc < LOW_BATTERY:
            why = ("我在充电，暂时不能移动。断开充电器后我再动。"
                   if charging else f"电量只剩 {soc:.0f}%，我先不动了。")
            if self._said_block:
                return {"done": True, "summary": self._summary("受安全条件限制，已停止")}
            self._said_block = True
            return {"tool": "speak", "args": {"text": why}}

        sectors = state.get("sectors") or {}
        front = sectors.get("center")
        left = min([v for v in (sectors.get("left"), sectors.get("far_left"))
                    if isinstance(v, (int, float))], default=None)
        right = min([v for v in (sectors.get("right"), sectors.get("far_right"))
                     if isinstance(v, (int, float))], default=None)

        if front is None:
            return {"tool": "look", "args": {}}

        # 目标已完成
        if self.target_distance > 0 and self.traveled >= self.target_distance - 0.10:
            return {"done": True, "summary": self._summary("到达目标距离")}

        # 2a) 连续走不动 → 强制转向换方向（避免重复撞同一面墙）
        if self._consecutive_fail >= 2:
            self._consecutive_fail = 0
            return {"tool": "turn", "args": {"angle_rad": TURN_MAX * self._turn_dir}}

        # 2b) 前方堵 → 转向宽的一侧
        if front < MIN_FRONT:
            self._turns_since_clear += 1
            if self._turns_since_clear > 6:
                return {"done": True,
                        "summary": self._summary("四周都太窄，放弃移动")}
            lv = left if left is not None else 0.0
            rv = right if right is not None else 0.0
            ang = TURN_MAX if lv >= rv else -TURN_MAX
            return {"tool": "turn", "args": {"angle_rad": ang}}

        self._turns_since_clear = 0

        # 3/4) 按余量选步长
        if front < 1.00:
            dx = min(STEP_SMALL, max(0.10, (front - MIN_FRONT) * 0.6))
        else:
            dx = STEP_NORMAL

        # 别超过剩余目标
        if self.target_distance > 0:
            dx = min(dx, max(0.10, self.target_distance - self.traveled))

        return {"tool": "navigate", "args": {"dx": round(dx, 2), "dy": 0.0,
                                            "max_xvel": 0.12}}

    # ---------------- 反馈 ----------------
    def observe_result(self, action: Dict[str, Any], result: Dict[str, Any]) -> None:
        """把工具结果记进来，用于进度判断。"""
        self.history.append({"action": action, "ok": bool(result.get("ok")),
                             "result": {k: v for k, v in result.items()
                                        if k != "sectors_after"}})
        ok = bool(result.get("ok"))
        if action.get("tool") == "navigate":
            if ok:
                try:
                    self.traveled += float(result.get("moved_m") or 0.0)
                except (TypeError, ValueError):
                    pass
                self._consecutive_fail = 0
            else:
                self._consecutive_fail += 1
                if self._consecutive_fail >= 2:
                    # 连续两次走不动 → 下次强制转向，不再撞同一面墙
                    self._turn_dir = -self._turn_dir
        elif action.get("tool") == "turn" and ok:
            self._consecutive_fail = 0

    def _summary(self, why: str) -> str:
        ok_n = sum(1 for h in self.history if h["ok"])
        return (f"离线模式结束（{why}）：执行 {len(self.history)} 步，"
                f"成功 {ok_n} 步，累计前进 {self.traveled:.2f}m")


def parse_goal(goal: str) -> Dict[str, Any]:
    """从一句话里抽目标距离与是否要返回。"""
    import re

    g = goal or ""
    dist = 0.0
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:米|m|M)", g)
    if m:
        dist = float(m.group(1))
    go_back = bool(re.search(r"(回去|返回|回到|原路)", g))
    # 形如 "导航到 x=2.2 y=1.8" 或 "去 (2.2, 1.8)"
    nav = None
    mx = re.search(r"[xX]\s*[=:：]\s*(-?[0-9]+(?:\.[0-9]+)?)", g)
    my = re.search(r"[yY]\s*[=:：]\s*(-?[0-9]+(?:\.[0-9]+)?)", g)
    if mx and my:
        nav = (float(mx.group(1)), float(my.group(1)))
    else:
        mp = re.search(r"\(\s*(-?[0-9]+(?:\.[0-9]+)?)\s*[,，]\s*(-?[0-9]+(?:\.[0-9]+)?)\s*\)", g)
        if mp:
            nav = (float(mp.group(1)), float(mp.group(2)))
    return {"target_distance": dist, "go_back": go_back, "nav_target": nav}
