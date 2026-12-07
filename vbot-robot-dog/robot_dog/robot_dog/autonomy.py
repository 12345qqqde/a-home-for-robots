"""GPT-6.1 SoL 驱动的机械狗自主规划。

架构：
    用户指令 → GPT-6.1 SoL（高层规划，输出 JSON 动作序列）
                  ↓
            本地安全层（雷达避障 + 限速）← 硬约束，LLM 无法绕过
                  ↓
            机械狗执行（表情/耳灯/速度/姿态）
                  ↓
            观测回传 → LLM 决定下一步（闭环）

关键设计：
  * LLM 只做**规划**，不直接控制速度——所有运动都过本地安全层
  * 雷达避障是**硬约束**，前方堵塞时 LLM 的移动指令会被拦截
  * 量子路径规划（metis 云端 SA）负责多点访问顺序

用法：
    python3 -m robot_dog.autonomy --goal "巡视一圈，避开障碍"
    python3 -m robot_dog.autonomy --goal "..." --max-steps 5
    python3 -m robot_dog.autonomy --dry-run --goal "..."   # 只规划不执行
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .lidar import AvoidDecision, LidarObstacle, ObstacleField
from .mission import Aorta, DogActuator, Perception, QuantumPlanner

# ---------------------------------------------------------------- 动作定义

ACTIONS = {
    "move": "移动（x 前进米、yaw 转向弧度）",
    "turn": "原地转向（yaw 弧度，正=左转）",
    "stop": "停止",
    "stand": "站起",
    "lie_down": "趴下",
    "emotion": "播放表情（name）",
    "ear_light": "耳灯（r,g,b,mode）",
    "speak": "语音播报（text）",
    "scan": "扫描环境（雷达 + 视觉）",
    "patrol": "多点巡检（points 坐标列表，走量子规划）",
    "backtrack": "原路返回（沿走过的路点回流到起点）",
}

SYSTEM_PROMPT = """你是 Vbot 机械狗（大头 DEV 极客版）的自主规划器。

## 设备真实能力（来自官方 vbot-lab 文档，不要臆造）
- 16 线激光雷达 5Hz，0.2–40m，水平 360° → 5 扇区障碍距离（左远/左/正前/右/右远）
- 1080P 双目相机 → JPEG 单帧，画面人体检测
- 14 个关节电机，官方步态 RL_TROT；姿态 LYING / STANDING
- 屏幕表情 141 种、耳灯 6 种模式、TTS 语音

## 运动只能通过官方 RCP 参数化预设下发（硬约束）
- 平移：atom/move_param.json，方向 base_action.MOVE_FORWARD / BACKWARD / LEFT / RIGHT，距离为正（米）
- 转向：atom/rotate_param.json，角度弧度
- **充电时（is_charger_connected=true）RCP 会拒绝一切机身运动**（rcp.admission.charging_blocked）
- 单次平移请 ≤1.5m，单次转向请 ≤0.8rad
- 服务/action 返回 SUCCEEDED 只表示受理或执行完，不代表物理到位；以姿态与雷达变化为准

## 你能用的动作（只能从这里选）
- scan          读雷达 5 扇区 + 视觉，返回环境结论（只读，随时可用）
- stand / lie_down  站起 / 趴下（官方 set_run_mode MANUAL=0 + lowlevel SAFE_LAYDOWN_SEQUENCE）
- translate     {"direction": "MOVE_FORWARD|MOVE_BACKWARD|MOVE_LEFT|MOVE_RIGHT", "distance_m": 0.3}
                **单步最大 0.3m**（本地硬限，写 1.0 也只会走 0.3m）
- rotate        {"angle_rad": 0.3}
- stop          停止
- emotion       {"name": "019_happy"}   （141 种，如 019_happy / 118_ENJOY / 126_PATTING_BACKHEAD）
- ear_light     {"r":0,"g":255,"b":128,"mode":2}   mode 0-5
- speak         {"text": "..."}
- backtrack     沿已走的路点原路返回

## 安全规则（本地安全层会强制执行，你只需合理规划）
1. 正前方 <0.4m 禁止前进，只能转向或停止
2. 正前方 <1.0m 一律不许前进（本地会直接拒绝），只能转向换方向
3. 正前方 ≥1.0m 才可前进，且单步最多 0.3m
4. 行进中前方掉到 0.45m 会立即紧急停车
4. 巡检要真正走动起来，不要原地打转；每个方向走 0.5-1.0m 再转向查看
3. 视觉未发现人时，不要假装向人问候
5. 每步最多 6 个动作
6. 目标已完成时返回空计划 []

## 输出格式
只输出 JSON，不要其他任何文字：
{{"plan": [{{"action": "scan"}}, {{"action": "rotate", "angle_rad": 0.3}}], "reason": "一句话理由"}}

## 当前环境
{env}"""


def _move_msg(what: str, val: float, r: Dict, memory: "SpatialMemory") -> str:
    """把 action 结果转成人能读的一句话，含官方错误码。"""
    if r.get("ok"):
        return f"{what} {val:+.2f} 完成，记忆 {len(memory.waypoints)} 点"
    err = r.get("error") or {}
    code = err.get("taskError", {}).get("code") or r.get("reply_code") or "未知"
    msg = err.get("error") or r.get("stderr") or ""
    if "charging" in str(code):
        return f"⛔ {what}被拒：正在充电（{code}）"
    st = r.get("status") or "?"
    return f"⛔ {what}失败：status={st} code={code} {str(msg)[:50]}"


# ---------------------------------------------------------------- 空间记忆


@dataclass
class Waypoint:
    """一个走过的路点。"""

    x: float                    # 累计前进距离（米，相对起点）
    y: float                    # 累计横向偏移（米）
    yaw: float                  # 累计朝向（弧度）
    stamp: float = field(default_factory=time.time)
    sectors: Optional[Dict[str, Optional[float]]] = None   # 该点的雷达快照
    action: str = ""            # 到这个点执行了什么动作

    def to_dict(self) -> Dict:
        return {
            "x": round(self.x, 3), "y": round(self.y, 3), "yaw": round(self.yaw, 3),
            "stamp": round(self.stamp, 2), "action": self.action,
            "sectors": self.sectors,
        }


class SpatialMemory:
    """空间记忆：记录走过的轨迹，支持原路返回。

    用途：
      1. 回流 —— 沿走过的路点原路返回
      2. 环境更新 —— 每个路点存一份雷达快照，对比变化
      3. 复盘 —— 整条轨迹可导出做 ACT 训练数据
    """

    def __init__(self) -> None:
        self.waypoints: List[Waypoint] = []
        self.x = 0.0          # 相对起点的累计位移（由里程计换算）
        self.y = 0.0
        self.yaw = 0.0
        self.origin: Optional[Dict] = None   # 里程计原点（首个位姿）
        self.raw: Dict = {}                  # 最近一次原始里程计
        self.start_time = time.time()

    def sync(self, odom: Dict, sectors: Optional[Dict] = None,
             action: str = "") -> Optional[Waypoint]:
        """用里程计真实位姿直接更新记忆（比指令距离累加可靠）。

        首次调用把当前位姿记为原点 (0,0,0)，之后记录相对位姿。
        实测：指令 0.3m 实际只走 0.157m —— 必须用里程计。
        """
        if not odom or odom.get("x") is None:
            return None
        if self.origin is None:
            self.origin = {"x": odom["x"], "y": odom["y"], "yaw": odom.get("yaw") or 0.0}
            self.x, self.y, self.yaw = 0.0, 0.0, 0.0
            wp = Waypoint(0.0, 0.0, 0.0, sectors=sectors, action=action or "origin")
            self.waypoints.append(wp)
            self.raw = dict(odom)
            return wp

        dx = odom["x"] - self.origin["x"]
        dy = odom["y"] - self.origin["y"]
        oy = self.origin.get("yaw") or 0.0
        # 把世界坐标差旋转到起点坐标系
        cy, sy = math.cos(-oy), math.sin(-oy)
        self.x = dx * cy - dy * sy
        self.y = dx * sy + dy * cy
        self.yaw = math.atan2(math.sin((odom.get("yaw") or 0.0) - oy),
                              math.cos((odom.get("yaw") or 0.0) - oy))
        self.raw = dict(odom)
        wp = Waypoint(self.x, self.y, self.yaw, sectors=sectors, action=action)
        self.waypoints.append(wp)
        return wp

    def record(self, dx: float, dyaw: float, sectors: Optional[Dict] = None,
               action: str = "") -> Waypoint:
        """记录一次运动后的位姿。

        dx: 前进距离（米），dyaw: 转向（弧度，正=左）
        """
        self.yaw += dyaw
        # 按当前朝向累加位移
        self.x += dx * math.cos(self.yaw)
        self.y += dx * math.sin(self.yaw)
        wp = Waypoint(x=self.x, y=self.y, yaw=self.yaw,
                      sectors=sectors, action=action)
        self.waypoints.append(wp)
        return wp

    def backtrack_plan(self) -> List[Dict]:
        """生成原路返回的动作序列。

        从当前位姿逐个回到历史路点，最后回到起点。
        """
        if not self.waypoints:
            return []
        plan: List[Dict] = []
        # 目标点序列：倒序的历史路点（不含当前最后一个）
        # 回到历史路点，最后回原点 (0,0,0)
        targets = list(reversed(self.waypoints[:-1])) + [
            Waypoint(0.0, 0.0, 0.0)]

        cur_x, cur_y, cur_yaw = self.x, self.y, self.yaw
        for tgt in targets:
            dx = tgt.x - cur_x
            dy = tgt.y - cur_y
            dist = math.hypot(dx, dy)
            if dist < 0.05:
                continue
            # 需要转到的朝向
            want = math.atan2(dy, dx)
            turn = want - cur_yaw
            # 归一化到 [-pi, pi]
            turn = (turn + math.pi) % (2 * math.pi) - math.pi
            # 拆成小步（每次不超过 0.8 弧度）
            while abs(turn) > 0.8:
                step = 0.8 if turn > 0 else -0.8
                plan.append({"action": "turn", "yaw": step})
                turn -= step
            if abs(turn) > 0.05:
                plan.append({"action": "turn", "yaw": round(turn, 3)})
            # 拆成小步（每次不超过 1.5 米）
            remain = dist
            while remain > 1.5:
                plan.append({"action": "move", "x": 1.5, "yaw": 0.0})
                remain -= 1.5
            if remain > 0.05:
                plan.append({"action": "move", "x": round(remain, 3), "yaw": 0.0})
            cur_x, cur_y, cur_yaw = tgt.x, tgt.y, want
        plan.append({"action": "stop"})
        return plan

    def env_changes(self) -> List[Dict]:
        """对比相邻路点的雷达快照，找出环境变化。"""
        changes: List[Dict] = []
        for i in range(1, len(self.waypoints)):
            a, b = self.waypoints[i - 1].sectors, self.waypoints[i].sectors
            if not a or not b:
                continue
            diff = {}
            for k in a:
                va, vb = a.get(k), b.get(k)
                if va is None or vb is None:
                    continue
                if abs(va - vb) > 0.3:      # 变化超过 0.3m 算显著
                    diff[k] = {"before": round(va, 2), "after": round(vb, 2)}
            if diff:
                changes.append({"waypoint": i, "changes": diff})
        return changes

    def to_dict(self) -> Dict:
        return {
            "n_waypoints": len(self.waypoints),
            "pose": {"x": round(self.x, 3), "y": round(self.y, 3),
                     "yaw": round(self.yaw, 3)},
            "duration_s": round(time.time() - self.start_time, 1),
            "waypoints": [w.to_dict() for w in self.waypoints],
            "env_changes": self.env_changes(),
        }


# ---------------------------------------------------------------- 观测


@dataclass
class Observation:
    """一次环境观测。"""

    posture: str = "UNKNOWN"
    motion: str = "UNKNOWN"
    action: str = ""
    sectors: Optional[Dict[str, Optional[float]]] = None
    n_persons: int = 0
    person_score: float = 0.0
    charging: bool = False             # 充电中禁止机身运动（官方准入）
    soc_percent: str = ""
    memory: Optional[Dict] = None      # 空间记忆摘要
    stamp: float = field(default_factory=time.time)

    def to_prompt(self) -> str:
        """转成给 LLM 的环境描述。"""
        lines = [
            f"姿态: {self.posture}  运动: {self.motion}  动作: {self.action}",
        ]
        if self.charging:
            lines.append("⚠️ 正在充电（is_charger_connected=true）—— 官方 RCP 禁止一切机身运动，"
                         "只能做表情/耳灯/语音/扫描，或先提示用户断开充电器")
        if self.soc_percent:
            lines.append(f"电量 {self.soc_percent}%")
        if self.memory:
            m = self.memory
            lines.append(
                f"已走 {m['n_waypoints']} 个路点，累计位移 "
                f"({m['pose']['x']:.2f}, {m['pose']['y']:.2f})m，朝向 {m['pose']['yaw']:.2f}rad"
            )
            if m.get("env_changes"):
                lines.append(f"环境变化 {len(m['env_changes'])} 处（雷达对比）")
        if self.sectors:
            s = self.sectors
            lines.append(
                f"雷达 5 扇区障碍距离(m): 左远={s.get('far_left')} 左={s.get('left')} "
                f"正前={s.get('center')} 右={s.get('right')} 右远={s.get('far_right')}"
            )
            front = s.get("center")
            if front is not None:
                if front < 0.4:
                    lines.append("⚠️ 正前方 <0.4m，禁止前进，只能转向或停止")
                elif front < 0.9:
                    lines.append("⚠️ 正前方偏窄(<0.9m)，只能小步前进(0.2-0.3m)")
                elif front < 1.5:
                    lines.append("正前方可行，建议中步前进(0.5m)")
        if self.n_persons:
            lines.append(f"视觉检测到 {self.n_persons} 人（最高置信度 {self.person_score:.2f}）")
        else:
            lines.append("视觉未检测到人")
        return "\n".join(lines)

    def to_dict(self) -> Dict:
        return {
            "posture": self.posture, "motion": self.motion, "action": self.action,
            "sectors": self.sectors, "n_persons": self.n_persons,
            "person_score": round(self.person_score, 3),
        }


# ---------------------------------------------------------------- 规划器


class LLMPlanner:
    """GPT-6.1 SoL 规划器。"""

    def __init__(self, api_key: Optional[str] = None, model: str = "gpt-6.1-sol") -> None:
        self.api_key = api_key or os.environ.get("OPENDEV_KEY", "")
        self.model = model
        self._client = None
        self.history: List[Dict[str, str]] = []

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _get_client(self):
        if self._client is None:
            try:
                from robot_quantum.llm_client import LLMClient

                self._client = LLMClient(api_key=self.api_key)
            except ImportError:
                # 机械狗上没有 robot_quantum，用内联实现
                self._client = _InlineLLM(self.api_key)
        return self._client

    def plan(self, goal: str, obs: Observation) -> Dict:
        """让 LLM 根据目标和观测给出动作序列。"""
        if not self.available:
            return self._fallback(goal, obs)

        sys_prompt = SYSTEM_PROMPT.replace("{env}", obs.to_prompt())
        messages = [{"role": "system", "content": sys_prompt}]
        # 带上历史（最多 3 轮）
        messages.extend(self.history[-6:])
        messages.append({"role": "user", "content": f"任务: {goal}\n\n请给出下一步动作序列（JSON）"})

        try:
            c = self._get_client()
            if hasattr(c, "chat_messages"):
                r = c.chat_messages(messages, model=self.model, max_tokens=800)
                text = r.content
            else:
                text = c.chat(messages[-1]["content"], system=sys_prompt,
                              model=self.model, max_tokens=800)
            parsed = self._parse(text)
            if parsed:
                self.history.append({"role": "user", "content": f"任务: {goal}"})
                self.history.append({"role": "assistant", "content": json.dumps(parsed, ensure_ascii=False)})
                return parsed
            return {"plan": [], "reason": f"LLM 输出解析失败: {text[:120]}",
                    "raw": text[:300], "fallback": True}
        except Exception as e:
            return self._fallback(goal, obs, error=f"{type(e).__name__}: {e}")

    @staticmethod
    def _parse(text: str) -> Optional[Dict]:
        """从 LLM 输出里提取 JSON。"""
        if not text:
            return None
        # 去掉 markdown 代码块
        t = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
        # 找最外层 { }
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except json.JSONDecodeError:
            # 尝试修复尾随逗号
            try:
                d = json.loads(re.sub(r",\s*([}\]])", r"\1", m.group(0)))
            except json.JSONDecodeError:
                return None
        if "plan" not in d or not isinstance(d["plan"], list):
            return None
        return d

    @staticmethod
    def _fallback(goal: str, obs: Observation, error: str = "") -> Dict:
        """LLM 不可用时的规则兜底。"""
        plan: List[Dict] = []
        front = (obs.sectors or {}).get("center")
        if obs.posture == "LYING":
            plan.append({"action": "stand"})
        if front is not None and front < 0.5:
            plan.append({"action": "emotion", "name": "101_LOOK_AROUND_B"})
            plan.append({"action": "turn", "yaw": 0.3})
        elif front is not None and front < 1.0:
            plan.append({"action": "move", "x": 0.2, "yaw": 0.0})
        else:
            plan.append({"action": "move", "x": 0.5, "yaw": 0.0})
        return {"plan": plan, "reason": "LLM 不可用，规则兜底",
                "fallback": True, "error": error}


class _InlineLLM:
    """机械狗上的最小 LLM 客户端（不依赖 robot_quantum 包）。

    关键：网关拦 Python 默认 User-Agent（403），必须显式设置。
    """

    UA = "roborsi/1.0 (+https://github.com/nssmd/RoboRSI)"

    def __init__(self, api_key: str, base: str = "https://api.openai-next.com/v1") -> None:
        self.api_key = api_key
        self.base = base

    def chat_messages(self, messages: List[Dict[str, str]],
                      model: str = "gpt-6.1-sol", max_tokens: int = 800):
        import ssl
        import urllib.error
        import urllib.request

        body = {"model": model, "messages": messages, "max_tokens": max_tokens}
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/chat/completions", data=data, method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "User-Agent": self.UA,      # 不加会被网关 403
                "Accept": "application/json",
            },
        )
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, timeout=90, context=ctx) as resp:
                out = resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"LLM HTTP {e.code}: {e.read().decode('utf-8','replace')[:200]}")
        d = json.loads(out)
        if "error" in d:
            raise RuntimeError(str(d["error"])[:200])

        # 注意：不要在 class body 里引用同名参数（会 NameError）
        from types import SimpleNamespace

        return SimpleNamespace(
            content=d["choices"][0]["message"]["content"],
            model=d.get("model", model),
            usage=d.get("usage", {}),
        )


# ---------------------------------------------------------------- 自主执行


@dataclass
class StepRecord:
    """一步执行的记录。"""

    step: int
    observation: Dict
    plan: List[Dict]
    reason: str
    executed: List[Dict]
    blocked: List[Dict]
    llm_used: bool
    elapsed_s: float

    def to_dict(self) -> Dict:
        return {
            "step": self.step,
            "observation": self.observation,
            "plan": self.plan,
            "reason": self.reason,
            "executed": self.executed,
            "blocked": self.blocked,
            "llm_used": self.llm_used,
            "elapsed_s": round(self.elapsed_s, 2),
        }


class Autonomy:
    """机械狗自主执行器。"""

    def __init__(self, infer_host: str = "192.168.43.8",
                 model: str = "gpt-6.1-sol",
                 use_lidar: bool = True, dry_run: bool = False) -> None:
        self.aorta = Aorta()
        self.dog = DogActuator(self.aorta)
        self.perc = Perception(self.aorta, infer_host=infer_host)
        self.planner_llm = LLMPlanner(model=model)
        self.quantum = QuantumPlanner(backend="sa")
        self.dry_run = dry_run
        # 避障传感器：**只用激光雷达**。
        # 雷达不可用时不降级到双目——双目精度不足，静默降级会掩盖问题。
        # 此时系统拒绝任何移动，并明确提示如何恢复。
        self.lidar: Optional[LidarObstacle] = None
        self.obstacle_name: Optional[str] = None
        if use_lidar:
            try:
                self.lidar = LidarObstacle(self.aorta)
                f = self.lidar.read(timeout=12)
                if f is not None and f.n_points > 100:
                    self.obstacle_name = "lidar"
                    print(f"[obstacle] 激光雷达就绪（{f.n_points} 点）", flush=True)
                else:
                    self.lidar = None
                    print("[obstacle] ⚠️ 激光雷达无数据 —— 将拒绝移动", flush=True)
                    print("[obstacle] 恢复方法：重启机器狗，或在 Vbot App 里开启建图/导航",
                          flush=True)
            except Exception as e:
                print(f"[obstacle] 激光雷达异常: {e}", flush=True)
        self.memory = SpatialMemory()
        self.records: List[StepRecord] = []
        # 速度驱动（后台线程 20Hz 发布，满足 bridge deadline/租约）
        self._driver = None
        if not dry_run:
            try:
                from .velocity import VelocityDriver

                self._driver = VelocityDriver()
            except Exception as e:
                print(f"[velocity] 初始化失败: {e}", flush=True)

    # ------------------------------------------------------------ 观测

    def observe(self, with_vision: bool = True) -> Observation:
        """采集一次环境观测。"""
        st = self.dog.status()
        obs = Observation(posture=st["posture"], motion=st["motion"], action=st["action"])
        try:
            b = self.dog.battery()
            obs.charging = bool(b.get("is_charger_connected"))
            obs.soc_percent = str(b.get("soc_percent") or "")
        except Exception:
            pass

        if self.lidar is not None:
            f = self.lidar.read(timeout=10)
            if f is not None:
                obs.sectors = f.to_dict()

        if with_vision:
            try:
                ps = self.perc.persons()
                obs.n_persons = len(ps)
                obs.person_score = max((p["score"] for p in ps), default=0.0)
            except Exception:
                pass

        # 首次观测即建立里程计原点
        if self.memory.origin is None:
            self.memory.sync(self.aorta.odometry(timeout=8), obs.sectors, "origin")

        # 每一步都带上空间记忆
        obs.memory = self.memory.to_dict()
        return obs

    # ------------------------------------------------------------ 执行

    def execute_action(self, act: Dict, obs: Observation) -> Tuple[bool, str]:
        """执行单个动作。返回 (是否执行, 说明)。"""
        name = act.get("action", "")

        # scan / stop 是只读安全的，dry-run 下也返回真实结果，
        # 否则 LLM 拿不到感知数据会一直重复扫描。
        if name == "scan":
            return True, self._scan_summary(obs)
        if name == "stop":
            if not self.dry_run:
                self.dog.stop()
            return True, "已停止"

        if self.dry_run:
            return True, "dry-run（未执行物理动作）"

        try:
            if name == "stand":
                return self.dog.stand(wait=4.0), "站立"
            if name == "lie_down":
                return self.dog.lie_down(wait=3.5), "趴下"
            if name == "stop":
                return self.dog.stop(), "停止"
            if name == "emotion":
                nm = act.get("name", "019_happy")
                return self.dog.emotion(nm, duration_ms=int(act.get("duration_ms", 2500))), f"表情 {nm}"
            if name == "ear_light":
                r = int(act.get("r", 0)); g = int(act.get("g", 255)); b = int(act.get("b", 128))
                md = int(act.get("mode", 2))
                return self.dog.ear_light(r, g, b, mode=md), f"耳灯 ({r},{g},{b})"
            if name == "speak":
                return self.dog.speak(str(act.get("text", ""))), f"播报 {act.get('text','')[:20]}"
            if name == "scan":
                return True, self._scan_summary(obs)
            if name in ("turn", "rotate"):
                ang = act.get("angle_rad", act.get("yaw", 0.0))
                ang = max(-0.8, min(0.8, float(ang)))
                return self._safe_turn(ang, obs)
                return ok, _move_msg("转向", ang, r, self.memory)
            if name in ("move", "translate"):
                d = act.get("distance_m", act.get("x", 0.0))
                direction = act.get("direction", "MOVE_FORWARD")
                return self._safe_move(float(d), direction, obs)
            if name == "patrol":
                pts = act.get("points") or []
                return self._patrol(pts)
            if name == "backtrack":
                r = self.backtrack()
                return r["done"] > 0, f"回流 {r['done']}/{r['planned']} 步"
            return False, f"未知动作 {name}"
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"

    @staticmethod
    def _scan_summary(obs: Observation) -> str:
        """把一次扫描压缩成结论，让 LLM 能据此决策。"""
        d = obs.sectors or {}
        front = d.get("center")
        left = min(d.get("left", float("inf")), d.get("far_left", float("inf")))
        right = min(d.get("right", float("inf")), d.get("far_right", float("inf")))
        parts = []
        if front is not None:
            parts.append(f"正前 {front:.2f}m")
            # 阈值必须与本地安全层一致：<0.4m 才真正被拦
            if front >= 1.5:
                parts.append("前方通畅，可大步前进(1.0m)")
            elif front >= 0.9:
                parts.append("前方可行，可中步前进(0.5m)")
            elif front >= 0.4:
                parts.append("前方偏窄，只能小步(0.2-0.3m)或转向")
            else:
                parts.append("前方过近禁止前进")
        parts.append(f"左 {left:.2f}m" if left != float("inf") else "左侧无数据")
        parts.append(f"右 {right:.2f}m" if right != float("inf") else "右侧无数据")
        if obs.n_persons:
            parts.append(f"视觉看到 {obs.n_persons} 人(置信度{obs.person_score:.2f})")
        else:
            parts.append("视觉未见人")
        parts.append(f"姿态 {obs.posture}")
        return "扫描结果: " + "；".join(parts)

    # ---- 行进中避障参数（严格：用户要求小步、绝不撞） ----
    STEP_MAX_M = 0.30        # 单步最大位移（1 米绝对不做）
    STEP_MIN_GAP_M = 1.00    # 起步前正前方至少要有这么空
    HARD_STOP_M = 0.45       # 行进中前方低于此值立刻停
    DRIVE_SPEED = 0.15       # 行进速度 m/s（很慢）
    MAX_WZ_AUTO = 0.40

    def _safe_turn(self, angle_rad: float, obs: Observation) -> Tuple[bool, str]:
        """闭环原地转向（里程计核对角度），带侧向雷达监控。"""
        from .velocity import _odom_pose

        if self.dog.charging():
            return False, "⛔ 正在充电，禁止机身运动"

        # 原地转向空间需求比平移低，但两侧太挤也拒绝
        if self.lidar is not None:
            f = self.lidar.read(timeout=8)
            if f is not None:
                nearest = min(f.distances.values())
                if nearest < 0.30:
                    return False, f"⛔ 周围仅 {nearest:.2f}m，空间不足，拒绝转向"

        drv = self._driver
        if drv is None:
            return False, "⛔ 速度驱动不可用"

        y0p = _odom_pose(self.aorta)
        if y0p is None or y0p[2] is None:
            return False, "⛔ 里程计不可用"

        sign = 1.0 if angle_rad >= 0 else -1.0
        sp = min(abs(0.45), self.MAX_WZ_AUTO) * sign
        if not drv.start(vx=0.0, vy=0.0, wz=sp):
            return False, "⛔ 速度发布器初始化失败"

        y0 = y0p[2]
        t0 = time.perf_counter()
        turned = 0.0
        try:
            while time.perf_counter() - t0 < 8.0:
                time.sleep(0.10)
                cur = _odom_pose(self.aorta)
                if cur and cur[2] is not None:
                    d = cur[2] - y0
                    turned = (d + math.pi) % (2 * math.pi) - math.pi
                    if abs(turned) >= abs(angle_rad) - 0.06:
                        break
        finally:
            drv.halt(settle=0.25)

        f2 = None
        try:
            f2 = self.lidar.read(timeout=8) if self.lidar else None
        except Exception:
            pass
        self.memory.sync(self.aorta.odometry(timeout=8),
                         f2.to_dict() if f2 else None,
                         f"turn {angle_rad:+.2f} got {turned:+.2f}")
        ok = abs(turned) >= abs(angle_rad) - 0.12
        return ok, (f"转向 {turned:+.2f}rad / 目标 {angle_rad:+.2f}rad"
                    f"  朝向 {self.memory.yaw:+.2f}rad{'' if ok else '  ⚠️ 未达标'}")

    def _safe_move(self, distance_m: float, direction: str,
                   obs: Observation) -> Tuple[bool, str]:
        """行进中实时避障的闭环平移（GPT-6.1-sol 只给方向，安全由这里卡死）。

        流程：
          1. 充电检查（官方 RCP 准入）
          2. 起步前雷达门槛：正前方不足 STEP_MIN_GAP_M 就直接拒绝，不试探
          3. 后台线程 20Hz 发速度（满足 bridge deadline/租约）
          4. **边跑边读雷达**：前方 < HARD_STOP_M 立即归零停车
          5. 里程计到位或超时即停；停止后更新空间记忆
        """
        from .velocity import VelocityDriver, _odom_pose

        # ---- 1. 充电检查 ----
        if self.dog.charging():
            return False, "⛔ 正在充电，官方 RCP 禁止机身运动。请断开充电器"

        # ---- 2. 雷达门槛（不满足就不动，不做试探性移动）----
        if self.lidar is None:
            return False, "⛔ 激光雷达不可用，拒绝移动"

        f0 = self.lidar.read(timeout=10)
        if f0 is None:
            return False, "⛔ 雷达无数据，拒绝移动"

        sectors = f0.distances
        forward = sectors.get("center", float("inf"))
        sign = -1.0 if direction == "MOVE_BACKWARD" else 1.0
        if direction in ("MOVE_LEFT", "MOVE_RIGHT"):
            sign = 0.0
            forward = min(sectors.get("center", float("inf")),
                          sectors.get("left" if direction == "MOVE_LEFT" else "right",
                                      float("inf")))
        reach = forward if direction != "MOVE_BACKWARD" else sectors.get("far_right", 0.0)

        target = min(abs(float(distance_m)), self.STEP_MAX_M)
        if target <= 0.01:
            return False, "平移距离过小"

        if reach < self.STEP_MIN_GAP_M:
            self.memory.record(0.0, 0.0, f0.to_dict(), f"blocked: gap {reach:.2f}m")
            return False, (f"⛔ 避障拦截：{direction} 方向仅 {reach:.2f}m 余量，"
                           f"需要 ≥{self.STEP_MIN_GAP_M:.1f}m 才起步。请改用转向或其他方向")

        # ---- 3/4. 闭环驱动 + 实时雷达监控 ----
        drv = self._driver
        if sign == 0.0:
            vy = self.DRIVE_SPEED * (1.0 if direction == "MOVE_LEFT" else -1.0)
            started = drv.start(vx=0.0, vy=vy, wz=0.0)
        else:
            started = drv.start(vx=sign * self.DRIVE_SPEED, vy=0.0, wz=0.0)
        if not started:
            return False, "⛔ 速度发布器初始化失败"

        p0 = _odom_pose(self.aorta)
        t0 = time.perf_counter()
        moved = 0.0
        aborted_reason = ""
        try:
            while time.perf_counter() - t0 < 15.0:
                time.sleep(0.12)
                # 实时雷达：前方近了就停（真正的避障）
                fl = self.lidar.read(timeout=6)
                if fl is not None:
                    front_now = fl.distances.get("center", float("inf"))
                    side_now = min(fl.distances.get("left", float("inf")),
                                   fl.distances.get("right", float("inf")))
                    if sign > 0 and front_now < self.HARD_STOP_M:
                        aborted_reason = f"行进中前方仅 {front_now:.2f}m，紧急停车"
                        break
                    if sign == 0.0 and side_now < self.HARD_STOP_M:
                        aborted_reason = f"侧向仅 {side_now:.2f}m，紧急停车"
                        break

                # 里程计到位判断
                cur = _odom_pose(self.aorta)
                if p0 and cur and p0[0] is not None and cur[0] is not None:
                    if sign != 0.0:
                        moved = math.hypot(cur[0] - p0[0], cur[1] - p0[1])
                    else:
                        moved = abs(cur[1] - p0[1]) if cur[1] is not None else 0.0
                    if moved >= target - 0.05:
                        break
        finally:
            drv.halt(settle=0.3)

        # ---- 5. 停止后更新记忆 ----
        f_end = None
        try:
            f_end = self.lidar.read(timeout=8)
        except Exception:
            pass
        odom = self.aorta.odometry(timeout=8)
        self.memory.sync(odom, (f_end or f0).to_dict(),
                         f"drive {direction} {target:.2f} moved {moved:.2f}")

        if aborted_reason:
            return False, f"⛔ {aborted_reason}（已走 {moved:.2f}m，目标 {target:.2f}m）"
        ok = moved >= target - 0.10
        return ok, (f"{direction} {moved:.2f}m / 目标 {target:.2f}m"
                    f"  位姿 ({self.memory.x:+.2f},{self.memory.y:+.2f},"
                    f"{self.memory.yaw:+.2f}){'' if ok else '  ⚠️ 未达标'}")

    def backtrack(self) -> Dict:
        """原路返回（回流）。"""
        plan = self.memory.backtrack_plan()
        print(f"[backtrack] 生成 {len(plan)} 步返回序列", flush=True)
        done, blocked = 0, 0
        for act in plan:
            ok, msg = self.execute_action(act, Observation())
            if ok:
                done += 1
            else:
                blocked += 1
                print(f"    ⛔ {msg}", flush=True)
                if "避障拦截" in msg:
                    # 被挡就停下，不硬闯
                    self.dog.stop()
                    break
            time.sleep(0.3)
        return {"planned": len(plan), "done": done, "blocked": blocked}

    def _patrol(self, points: List) -> Tuple[bool, str]:
        """多点巡检（量子规划顺序）。"""
        if not points:
            return False, "没有巡检点"
        pts = [(float(p[0]), float(p[1])) for p in points]
        plan = self.quantum.plan(pts)
        best = plan["best"]
        src = best["source"]
        order = best["order"]
        print(f"    量子规划 ({src}): {order}  {best['length']}m", flush=True)
        visited = 0
        for idx in order:
            x, y = pts[idx]
            d = math.hypot(x, y)
            ok, msg = self._safe_move(d if d > 0 else 0.3, 0.0, Observation())
            if ok:
                visited += 1
                time.sleep(0.5)
        return visited > 0, f"巡检 {visited}/{len(order)} 点（{src}）"

    # ------------------------------------------------------------ 主循环

    def run(self, goal: str, max_steps: int = 5) -> Dict:
        """跑自主循环。"""
        print("=" * 68)
        print(f"自主规划 | 目标: {goal}")
        print(f"LLM: {self.planner_llm.model}  "
              f"避障: {self.obstacle_name or '无'}  dry-run: {self.dry_run}")
        print("=" * 68, flush=True)

        for step in range(1, max_steps + 1):
            t0 = time.time()
            print(f"\n--- 第 {step}/{max_steps} 步 ---", flush=True)

            obs = self.observe(with_vision=(step == 1 or step % 2 == 0))
            print(f"[观测]\n{obs.to_prompt()}", flush=True)

            result = self.planner_llm.plan(goal, obs)
            plan = result.get("plan", [])
            reason = result.get("reason", "")
            llm_used = not result.get("fallback", False)
            print(f"[规划] {'LLM' if llm_used else '兜底'}: {reason}", flush=True)
            for i, a in enumerate(plan):
                print(f"    {i+1}. {json.dumps(a, ensure_ascii=False)}", flush=True)

            executed, blocked = [], []
            for act in plan[:6]:
                ok, msg = self.execute_action(act, obs)
                rec = {"action": act.get("action"), "ok": ok, "msg": msg}
                (executed if ok else blocked).append(rec)
                print(f"    {'✅' if ok else '⛔'} {msg}", flush=True)
                time.sleep(1.0)   # 给 bridge 释放上一个目标的时间（单目标约束）

            # 把执行结果回传 LLM，让它知道发生了什么（否则会重复同一动作）
            feedback = [f"{'成功' if r['ok'] else '失败'}: {r['action']} → {r['msg']}"
                        for r in executed + blocked]
            if feedback:
                lines = "\n".join(f"- {f}" for f in feedback)
                self.planner_llm.history.append({
                    "role": "user",
                    "content": (
                        "上一步执行结果：\n" + lines
                        + "\n请根据结果决定下一步；如果目标已完成，返回空计划 []。"
                    ),
                })

            self.records.append(StepRecord(
                step=step, observation=obs.to_dict(), plan=plan, reason=reason,
                executed=executed, blocked=blocked, llm_used=llm_used,
                elapsed_s=time.time() - t0,
            ))

            # 目标完成判断：LLM 给空计划
            if not plan:
                print("[完成] LLM 返回空计划，任务结束", flush=True)
                break

        try:
            if self._driver is not None:
                self._driver.halt(settle=0.3)
                self._driver.close()
        except Exception:
            pass

        print("\n" + "=" * 68)
        print(f"完成 {len(self.records)} 步")
        m = self.memory.to_dict()
        print(f"空间记忆: {m['n_waypoints']} 个路点  "
              f"位姿 ({m['pose']['x']:.2f}, {m['pose']['y']:.2f}, {m['pose']['yaw']:.2f})  "
              f"环境变化 {len(m['env_changes'])} 处")
        print("=" * 68, flush=True)
        return {
            "steps": len(self.records),
            "records": [r.to_dict() for r in self.records],
            "memory": m,
        }


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser(description="GPT-6.1 SoL 驱动的机械狗自主规划")
    ap.add_argument("--goal", required=True, help="任务目标")
    ap.add_argument("--max-steps", type=int, default=4)
    ap.add_argument("--model", default="gpt-6.1-sol")
    ap.add_argument("--infer-host", default="10.20.40.36")
    ap.add_argument("--dry-run", action="store_true", help="只规划不执行")
    ap.add_argument("--no-lidar", action="store_true")
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    a = Autonomy(infer_host=args.infer_host, model=args.model,
                 use_lidar=not args.no_lidar, dry_run=args.dry_run)
    try:
        out = a.run(args.goal, max_steps=args.max_steps)
    except KeyboardInterrupt:
        print("\n[autonomy] 中断", flush=True)
        a.dog.stop()
        out = {"steps": len(a.records), "interrupted": True}

    if args.log:
        with open(args.log, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2, default=str)
        print(f"[autonomy] 日志写入 {args.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
