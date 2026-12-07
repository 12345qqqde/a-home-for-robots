"""RoboRSI 角色链（精简落地）：Planner → Engineer(tool loop) → 终局汇报。

逻辑完全按 RoboRSI：
  * Planner 只出计划文本，不碰机器人
  * Engineer 通过 skills/base/<prim>/vbot/policy.py 的 dispatch_runtime 调工具循环
  * 每次工具调用返回 (result_dict, Observation)，结果回灌给 Engineer
  * 安全限位在 Env / SDK，不在 prompt（prompt 只描述能力与门槛）
  * check_success() 真机返回 None，终局由 Engineer 汇报 + 人确认

用法：
    python3 -m roborsi.embodied.embodiment.vbot.agent --task patrol_area
    python3 -m roborsi.embodied.embodiment.vbot.agent --task look_around --steps 3
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

# --- 让 `python -m roborsi...` 与直接运行都能找到包 ---
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))   # -> 仓库根
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from roborsi.embodied.agent_loop.env import Observation, get_backend   # noqa: E402
from roborsi.embodied.embodiment.vbot.env import VbotEnv               # noqa: E402

# ==================== 工具清单（暴露给 GPT-6.1-sol）====================
SKILLS: List[Dict[str, Any]] = [
    {
        "name": "look",
        "desc": "读取激光雷达 5 扇区距离 + 视觉人数 + 姿态/电量，返回可行方向结论。只读，安全。",
        "args": {},
    },
    {
        "name": "get_pose",
        "desc": "读取里程计位姿(x,y,yaw)、姿态、电量、是否在充电。只读。",
        "args": {},
    },
    {
        "name": "navigate",
        "desc": ("让机械狗用它自己的导航栈走到相对目标点（local 帧，单位米）。"
                 "硬限：单次 |dx|,|dy| ≤ 0.30m；正前方 <0.45m 会被拒绝；"
                 "途中前方掉到 0.38m 会自动急停。"),
        "args": {"dx": "前进米数（±0.30 内）",
                 "dy": "左移米数（±0.30 内）",
                 "yaw": "可选，到达时朝向（弧度）",
                 "max_xvel": "可选，最大前向速度，默认 0.12，上限 0.15"},
    },
    {
        "name": "turn",
        "desc": "原地转向，正数=逆时针（弧度）。硬限 ±1.2rad。周围 <0.30m 会拒绝。",
        "args": {"angle_rad": "转向弧度"},
    },
    {
        "name": "navigate_to",
        "desc": ("激光雷达导航：建图 → A* 规划 → 沿路径执行 → 遇阻重规划，"
                 "一次到点。用于去远处目标（>0.3m），比 navigate 步进更可靠。"),
        "args": {"x": "目标 x（米，机器人局部坐标，x 向前）",
                 "y": "目标 y（米，局部坐标，y 向左）",
                 "world": "可选 true，表示 x/y 是世界坐标",
                 "replans": "可选，最多重规划次数，默认 3"},
    },
    {
        "name": "recall",
        "desc": ("查询长期雷达空间记忆（SQLite 持久化，跨会话可读）："
                 "走过哪些点、每个点的雷达读数、环境变化、最窄位置。"),
        "args": {"n": "最近多少条，默认 12",
                 "near": "可选 [x, y]，查该位置附近记录",
                 "changes": "可选 true，返回雷达前后对比",
                 "narrow": "可选整数，返回最窄的几个位置"},
    },
    {
        "name": "backtrack",
        "desc": ("沿长期记忆原路返回，每次只执行几步（逐步验证，不硬闯）。"
                 "plan=true 只返回完整序列不执行。"),
        "args": {"max_steps": "本次最多走几步，默认 4，上限 8",
                 "plan": "可选 true，只看计划"},
    },
    {
        "name": "scene_change",
        "desc": ("只读校验：间隔 N 秒取两帧画面比对，判断现场是否有人移动/场景变化。"
                 "不产生任何运动。"),
        "args": {"wait_s": "间隔秒，默认 1.5，范围 0.5-10",
                 "threshold": "变化像素比例阈值，默认 0.02"},
    },
    {
        "name": "stop",
        "desc": "立即停止（显式归零速度）。",
        "args": {},
    },
    {
        "name": "stand",
        "desc": "站起或趴下。to='stand' 或 'lie'。",
        "args": {"to": "stand | lie"},
    },
    {
        "name": "speak",
        "desc": "语音播报。mode=1 TTS 文本，mode=0 预置音效名（如 confirm）。",
        "args": {"text": "要说的内容", "mode": "可选 0/1，默认 1"},
    },
    {
        "name": "emotion",
        "desc": "屏幕表情 + 可选耳灯。emotion_id 19=happy 118=enjoy 126=拍后脑。",
        "args": {"emotion_id": "整数",
                 "duration_ms": "可选毫秒",
                 "ear_light": "可选 [r,g,b]"},
    },
]

SYSTEM = """你是 Vbot 机械狗（大头 DEV 极客版）的 Engineer。

## 设备事实（来自官方 vbot-lab 文档与现场实测，不要臆造）
- 16 线激光雷达 5Hz，5 扇区：far_left / left / center / right / far_right（米）
- 1080P 双目 → JPEG 单帧 + 画面人体检测
- 姿态 LYING / STANDING；官方步态 RL_TROT
- **运动统一走机械狗自身导航栈**（你对它下发目标点，它自己规划与避障）
- 充电中（is_charger_connected=true）机身运动会被拒绝
- 屏幕表情 141 种、耳灯 6 种模式、TTS 语音

## 你必须遵守的安全门槛（本地会强制执行，越界会被直接拒绝）
- 单次 navigate 的 |dx|,|dy| ≤ 0.30m
- 正前方 center < 0.45m：一律不许前进，只能 turn 或改用侧向/后退
- 正前方 0.45–1.00m：只允许 0.2m 以内的小步
- 行进中前方掉到 0.38m：本地自动急停
- 周围任一扇区 < 0.30m：禁止转向

## 工作方式
每次只输出一步：选一个工具 + 参数。看到结果再决定下一步。
- 结果里 ok=false 就换策略，不要重复同一个失败调用
- 目标完成时输出 {"done": true, "summary": "..."}
- 不要虚构雷达读数，只依据工具返回的 sectors / front_m

## 输出格式（只输出 JSON，不要别的话）
{"tool": "look", "args": {}}
或
{"done": true, "summary": "已巡检并回到起点"}
"""


# ==================== LLM 客户端（OpenDev）====================
class OpenDevLLM:
    """网关拦 Python 默认 UA（403），必须带正常 User-Agent。"""

    UA = "roborsi/1.0 (+https://github.com/nssmd/RoboRSI)"

    def __init__(self, api_key: Optional[str] = None,
                 base: str = "https://api.openai-next.com/v1",
                 model: str = "gpt-6.1-sol") -> None:
        self.api_key = api_key or os.environ.get("OPENDEV_KEY", "")
        self.base = base.rstrip("/")
        self.model = model

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages: List[Dict[str, str]], max_tokens: int = 700) -> str:
        import ssl
        import urllib.error

        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens,
                "temperature": 0.2}
        req = urllib.request.Request(
            f"{self.base}/chat/completions",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     "User-Agent": self.UA,
                     "Accept": "application/json"})
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, timeout=90, context=ctx) as resp:
                d = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"LLM HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")
        if "error" in d:
            raise RuntimeError(str(d["error"])[:200])
        return d["choices"][0]["message"]["content"]


# ==================== 技能调度 ====================
@dataclass
class SkillState:
    env: VbotEnv


_MOD_CACHE: Dict[str, Any] = {}


def load_policy(prim: str):
    key = f"roborsi.embodied.skills.base.{prim}.vbot.policy"
    if key not in _MOD_CACHE:
        _MOD_CACHE[key] = importlib.import_module(key)
    return _MOD_CACHE[key]


def call_skill(state: SkillState, name: str, args: Dict) -> Tuple[Dict, Observation]:
    if name not in {s["name"] for s in SKILLS}:
        return {"ok": False, "reason": f"unknown skill {name}"}, state.env.take_snapshot()
    mod = load_policy(name)
    return mod.dispatch_runtime(state, args or {})


# ==================== 角色：Planner / Engineer ====================
def planner(llm: Optional[OpenDevLLM], env: VbotEnv, task: str,
            obs: Observation) -> str:
    """Planner：把任务拆成可执行步骤（只出文本，不碰机器人）。"""
    if llm is None or not llm.available:
        return f"1) look 确认空间\n2) 按安全余量小步 navigate/turn\n3) 返回起点并汇报（任务 {task}）"
    sysmsg = ("你是 RoboRSI 的 Planner。只输出 3-6 步的可执行计划，"
              "不许调用工具，不许编造传感器数据。设备运动硬限：单步 ≤0.30m，"
              "正前方 <0.45m 不许前进。")
    state_desc = json.dumps(obs.state, ensure_ascii=False, default=str)[:900]
    try:
        return llm.chat([
            {"role": "system", "content": sysmsg},
            {"role": "user",
             "content": f"任务：{task}\n当前观测：{state_desc}\n请给出计划。"},
        ], max_tokens=400).strip()
    except Exception as e:
        return f"(planner 失败: {e})"


def parse_action(text: str) -> Optional[Dict]:
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", m.group(0)))
        except json.JSONDecodeError:
            return None


def engineer_loop(llm: Optional[OpenDevLLM], env: VbotEnv,
                  max_steps: int = 6, verbose: bool = True,
                  offline: bool = False) -> Dict:
    """Engineer：工具循环。LLM 选工具，skill 执行，结果回灌。"""
    state = SkillState(env=env)
    hist: List[Dict[str, str]] = []
    engine = None
    if offline:
        from roborsi.embodied.embodiment.vbot.offline_engine import (
            OfflineEngine, parse_goal,
        )
        g = parse_goal(env.task)
        engine = OfflineEngine(goal=env.task,
                               target_distance=g["target_distance"],
                               max_steps=max_steps)
        if g.get("nav_target"):
            engine._nav_target = g["nav_target"]

    obs0 = env.take_snapshot()
    plan = planner(llm, env, env.task, obs0)
    if verbose:
        print(f"[Planner] {env.task}")
        for line in plan.splitlines()[:8]:
            if line.strip():
                print(f"   {line.strip()}")
        print()

    tools_desc = "\n".join(
        f"- {s['name']}: {s['desc']}  参数 {json.dumps(s['args'], ensure_ascii=False)}"
        for s in SKILLS)

    records: List[Dict[str, Any]] = []
    for step in range(1, max_steps + 1):
        obs = env.take_snapshot()
        mem_sum = json.dumps(obs.extras.get("memory", {}), ensure_ascii=False)
        env_summary = json.dumps(
            {k: obs.state.get(k) for k in
             ("sectors", "posture", "charging", "soc_percent", "persons")},
            ensure_ascii=False, default=str)

        msgs = [{"role": "system", "content": SYSTEM
                 + f"\n\n## 可用工具\n{tools_desc}\n\n## 计划\n{plan}"}]
        msgs.extend(hist[-10:])
        msgs.append({"role": "user",
                     "content": (f"第 {step}/{max_steps} 步。当前环境：{env_summary}\n"
                                 f"长期记忆：{mem_sum}\n请给出下一步（JSON）。")})

        if engine is not None:
            act = engine.decide(obs.state)
        elif llm is None or not llm.available:
            act = _fallback_action(obs)
        else:
            try:
                act = parse_action(llm.chat(msgs))
            except Exception as e:
                if verbose:
                    print(f"  [LLM 失败] {type(e).__name__}: {e}")
                act = _fallback_action(obs)

        if act is None:
            act = _fallback_action(obs)

        if act.get("done"):
            if verbose:
                print(f"[Engineer] 完成：{act.get('summary', '')}")
            records.append({"step": step, "done": True, "summary": act.get("summary", "")})
            break

        tool = act.get("tool") or act.get("action")
        args = act.get("args") or {}
        if verbose:
            print(f"[{step}] {tool} {json.dumps(args, ensure_ascii=False)}")

        res, new_obs = call_skill(state, tool, args)
        brief = {k: v for k, v in res.items() if k not in ("sectors_after",)}
        if verbose:
            flag = "OK " if res.get("ok") else "ERR"
            print(f"     {flag} {json.dumps(brief, ensure_ascii=False, default=str)[:300]}")

        records.append({"step": step, "tool": tool, "args": args, "result": brief,
                        "ok": res.get("ok", False)})
        if engine is not None:
            engine.observe_result({"tool": tool, "args": args}, res)

        hist.append({"role": "assistant",
                     "content": json.dumps({"tool": tool, "args": args}, ensure_ascii=False)})
        hist.append({"role": "user",
                     "content": "结果：" + json.dumps(brief, ensure_ascii=False, default=str)[:600]
                                + "\n若目标已完成，输出 {\"done\": true, \"summary\": \"...\"}"})

    return {"task": env.task, "plan": plan, "steps": records,
            "env_log": env.log[-40:]}


def _fallback_action(obs: Observation) -> Dict:
    """无 LLM 或解析失败时的安全兜底：只读 + 不冒险。"""
    s = obs.state.get("sectors") or {}
    front = s.get("center")
    if obs.state.get("charging"):
        return {"tool": "speak", "args": {"text": "我在充电，暂时不能移动"}}
    if front is None:
        return {"tool": "look", "args": {}}
    if front < 0.45:
        return {"tool": "turn", "args": {"angle_rad": 0.4}}
    return {"tool": "navigate", "args": {"dx": 0.2, "dy": 0.0}}


def main() -> int:
    ap = argparse.ArgumentParser(description="RoboRSI × Vbot 机器狗")
    ap.add_argument("--task", default="look_around")
    ap.add_argument("--steps", type=int, default=6)
    ap.add_argument("--model", default="gpt-6.1-sol")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--offline", action="store_true", help="不用 LLM，走确定性离线引擎")
    ap.add_argument("--backend", default="vbot-dog",
                    help="vbot-dog 真机 / vbot-sim 仿真")
    ap.add_argument("--scene", default="room", help="仿真场景（--backend vbot-sim 时生效）")
    ap.add_argument("--motion-mode", default="gait", choices=["gait", "kinematic"],
                    help="gait=只驱动关节（物理涌现）；kinematic=运动学基座（不代表动力学）")
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    if args.backend == "vbot-sim":
        from roborsi.embodied.embodiment.vbot.sim import make_sim_backend
        make_sim_backend(scene=args.scene)
    elif args.backend == "vbot-mj":
        from roborsi.embodied.embodiment.vbot.backend import make_mj_backend
        make_mj_backend(motion_mode=args.motion_mode)
    backend = get_backend(args.backend)
    env: VbotEnv = backend.make_env(args.task)

    llm = None if args.no_llm else OpenDevLLM(model=args.model)
    print("=" * 66)
    print(f"RoboRSI | backend={backend.name} task={args.task}")
    print(f"Engineer: {'离线确定性引擎' if args.offline else (llm.model if llm and llm.available else '规则兜底')}")
    print("=" * 66)

    try:
        env.reset(seed=0)
        out = engineer_loop(llm, env, max_steps=args.steps, offline=args.offline)
    except KeyboardInterrupt:
        print("\n[中断] 停止机器人")
        out = {"interrupted": True}
    finally:
        env.close()

    if args.log:
        with open(args.log, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2, default=str)
        print(f"\n日志 → {args.log}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
