"""对话驱动：你说人话 → GPT-6.1-sol 理解 → 自己调工具干活 → 用自然语言回你。

和 agent.py 的区别：
  agent.py  单任务一次性跑（--task）
  chat.py   多轮对话，带上下文与长期记忆，每次你说一句它判断该聊还是该动

用法：
    python3 -m roborsi.embodied.embodiment.vbot.chat
    python3 -m roborsi.embodied.embodiment.vbot.chat --say "看看周围有什么" --turns 3

安全：
  所有运动仍走 SDK 硬限（单步 ≤0.30m、前方 <0.45m 拒绝、行进中 0.38m 急停）。
  模型无法绕过——参数会被夹、门槛会被拒。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(_HERE)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from roborsi.embodied.agent_loop.env import Observation, get_backend   # noqa: E402
from roborsi.embodied.embodiment.vbot.agent import (                   # noqa: E402
    OpenDevLLM, SKILLS, SkillState, call_skill, load_policy,
)

SYSTEM = """你是 Vbot 机器狗（大头 DEV 极客版）的大脑，正在和人对话。

## 你的能力（通过工具，不是嘴上说）
{s_tools}

## 设备真实情况（不要臆造）
- 16 线激光雷达 5Hz，5 扇区：far_left/left/center/right/far_right（米）
- 运动走机械狗自身导航栈：你给目标点，它自己规划与避障
- 硬限（本地强制执行）：单步 ≤0.30m；正前方 <0.45m 不许前进；行进中 0.38m 自动急停；
  任一扇区 <0.30m 禁止转向；充电中禁止机身运动
- 长期记忆在 SQLite 里，跨会话保留：走过哪些点、每点雷达读数、环境变化

## 对话规则
1. 先理解用户的真实意图，再决定「只回答」还是「动手」
2. 需要动手就一次只调一个工具，看结果再决定；不要凭空猜雷达数值
3. 工具返回 ok=false，就换策略或如实告诉用户做不到，不要重复同一个失败调用
4. 用简短自然的口语回答（像机器人说话），不要 Markdown，不要长篇
5. 用户问「你记得/去过/看到」就调 recall；用户说「回去/原路返回」就调 backtrack

## 输出格式（只输出 JSON，不要别的话）
只回答：{{"reply": "…"}}
要动手：{{"tool": "look", "args": {{}}}}
做完收尾：{{"reply": "…", "done": true}}
"""


def build_system() -> str:
    tools = "\n".join(
        f"- {s['name']}: {s['desc']}  参数 {json.dumps(s['args'], ensure_ascii=False)}"
        for s in SKILLS)
    return SYSTEM.replace("{s_tools}", tools)


def parse_json(text: str) -> Optional[Dict]:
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


def env_context(env, obs: Observation) -> str:
    st = obs.state
    mem = obs.extras.get("memory", {})
    parts = [
        f"姿态={st.get('posture')} 电量={st.get('soc_percent')}% "
        f"充电={st.get('charging')}",
        f"位姿={json.dumps(st.get('odom'), ensure_ascii=False)}",
        f"雷达={json.dumps(st.get('sectors'), ensure_ascii=False)}",
        f"视觉人数={st.get('persons')}",
        f"长期记忆={json.dumps(mem, ensure_ascii=False)}",
    ]
    return "\n".join(parts)


def humanize(tool: str, r: Dict) -> str:
    """把工具结果翻成人话。"""
    if not r.get("ok"):
        reason = str(r.get("reason") or "")
        mapping = {
            "charging_blocked": "我在充电，动不了",
            "insufficient_clearance": "前面太窄了，我不敢往前",
            "insufficient_space": "周围太挤，转不开",
            "lidar_unavailable": "雷达没数据，我不动",
            "odometry_unavailable": "读不到位姿，我不敢动",
        }
        return mapping.get(reason, f"没做成（{reason or '未知原因'}）")

    if tool == "look":
        f = r.get("front_m")
        v = r.get("verdict") or ""
        p = r.get("persons") or 0
        who = f"，看到 {p} 个人" if p else "，没看到人"
        pos = r.get("posture") or ""
        return f"正前方 {f:.2f} 米，{v}{who}；我现在是{pos}。" if isinstance(f, (int, float)) \
            else f"{v}{who}。"
    if tool == "get_pose":
        o = r.get("odom") or {}
        return (f"电量 {r.get('soc_percent')}%，位置 ({o.get('x')}, {o.get('y')})，"
                f"朝向 {o.get('yaw')} 弧度，{'正在充电' if r.get('charging') else '没在充电'}。")
    if tool in ("navigate",):
        return f"走了 {r.get('moved_m')} 米（目标 {r.get('target_m')} 米）。" \
            if r.get("reason") is None else f"走到一半停了：{r.get('reason')}。"
    if tool == "turn":
        return f"转了 {r.get('turned_rad')} 弧度（目标 {r.get('target_rad')}）。"
    if tool == "stop":
        return "停了。"
    if tool == "stand":
        return f"现在是{r.get('posture')}。"
    if tool == "speak":
        return "说完了。"
    if tool == "emotion":
        return f"表情 {r.get('emotion_id')} 播了。"
    if tool == "navigate_to":
        if r.get("reached"):
            lg = r.get("log") or [{}]
            return (f"到了。{len(lg)} 次规划，最终偏差 {r.get('error_m')} 米，"
                    f"地图可通行 {r.get('map_cells',{}).get('free')} 格、"
                    f"障碍 {r.get('map_cells',{}).get('occupied')} 格。")
        return f"没到，差 {r.get('error_m')} 米。"
    if tool == "recall":
        sm = r.get("summary") or {}
        return (f"我记得走过 {sm.get('total_db_waypoints')} 个点，"
                f"本程 {sm.get('this_session_waypoints')} 个，"
                f"累计 {sm.get('traveled_m')} 米，环境变化 {sm.get('env_changes')} 处。")
    if tool == "backtrack":
        return f"往回走了 {r.get('executed')} 步，还剩 {r.get('remaining_steps')} 步。"
    if tool == "scene_change":
        return f"{r.get('verdict')}（差异 {r.get('changed_ratio')}）。"
    return json.dumps({k: v for k, v in r.items() if k != "sectors"},
                      ensure_ascii=False, default=str)[:160]


def one_turn_offline(env, state: SkillState, user_text: str,
                     verbose: bool = True) -> str:
    """离线：本地意图解析 → 直接执行 → 用模板话术回复（无网络）。"""
    from roborsi.embodied.embodiment.vbot.s600_llm_gateway import parse_intent

    intent = parse_intent(user_text)
    if intent is None:
        return ("我现在连不上大脑（LLM 不在线），只能听懂这些："
                "看周围、多少电、往前走 N 米、左/右转 N、左/右移 N、回去、"
                "开始/停止、撒个娇、对比画面有没有变化。")

    if verbose:
        print(f"   → {intent.get('tool')} {json.dumps(intent.get('args', {}), ensure_ascii=False)}")
    res, _ = call_skill(state, intent["tool"], intent.get("args") or {})
    brief = {k: v for k, v in res.items() if k != "sectors_after"}
    if verbose:
        mark = "OK " if res.get("ok") else "ERR"
        print(f"     {mark} {json.dumps(brief, ensure_ascii=False, default=str)[:220]}")

    return humanize(intent["tool"], res)


def one_turn(llm: OpenDevLLM, env, state: SkillState,
             history: List[Dict[str, str]], user_text: str,
             max_tools: int = 4, verbose: bool = True) -> str:
    """处理用户一句话：可能多轮工具调用，最后给自然语言回复。"""
    history.append({"role": "user", "content": user_text})
    final = ""

    for i in range(max_tools + 1):
        obs = env.take_snapshot()
        msgs = [{"role": "system", "content": build_system()}]
        msgs.extend(history[-12:])
        msgs.append({"role": "user", "content":
                     f"（系统给你的当前状态，不要照读）\n{env_context(env, obs)}\n"
                     f"请输出 JSON。"})

        try:
            raw = llm.chat(msgs, max_tokens=500)
        except Exception as e:
            final = f"我这边模型连不上了：{e}"
            break

        act = parse_json(raw)
        if act is None:
            final = raw.strip()[:300]
            break

        if "tool" in act or "action" in act:
            tool = act.get("tool") or act.get("action")
            args = act.get("args") or {}
            if verbose:
                print(f"   → {tool} {json.dumps(args, ensure_ascii=False)}")
            res, _ = call_skill(state, tool, args)
            brief = {k: v for k, v in res.items() if k != "sectors_after"}
            if verbose:
                mark = "OK " if res.get("ok") else "ERR"
                print(f"     {mark} {json.dumps(brief, ensure_ascii=False, default=str)[:220]}")
            history.append({"role": "assistant",
                            "content": json.dumps({"tool": tool, "args": args},
                                                  ensure_ascii=False)})
            history.append({"role": "user",
                            "content": "工具结果：" +
                                       json.dumps(brief, ensure_ascii=False,
                                                  default=str)[:600]})
            continue

        final = str(act.get("reply") or act.get("summary") or "").strip()
        if act.get("done"):
            final = final or "好了。"
        break

    history.append({"role": "assistant", "content": final})
    return final


def main() -> int:
    ap = argparse.ArgumentParser(description="和机械狗对话")
    ap.add_argument("--model", default="gpt-6.1-sol")
    ap.add_argument("--endpoint", default=os.environ.get(
        "LLM_ENDPOINT", "http://192.168.43.8:8080/v1"),
        help="LLM 端点，默认 S600 加速网关")
    ap.add_argument("--offline", action="store_true",
                    help="完全不用 LLM：本地意图解析 + 确定性引擎")
    ap.add_argument("--backend", default="vbot-dog",
                    help="vbot-dog 真机 / vbot-sim 仿真")
    ap.add_argument("--scene", default="room")
    ap.add_argument("--motion-mode", default="kinematic",
                    choices=["gait", "kinematic"],
                    help="仅 vbot-mj：gait=只驱动关节；kinematic=运动学基座（导航验证用）")
    ap.add_argument("--say", default=None, help="非交互：说一句就退出")
    ap.add_argument("--turns", type=int, default=6, help="--say 模式下最多几轮工具调用")
    ap.add_argument("--instruction", default="对话交互")
    ap.add_argument("--log", default=None)
    args = ap.parse_args()

    if args.backend == "vbot-sim":
        from roborsi.embodied.embodiment.vbot.sim import make_sim_backend
        make_sim_backend(scene=args.scene)
    elif args.backend == "vbot-mj":
        from roborsi.embodied.embodiment.vbot.backend import make_mj_backend
        make_mj_backend(motion_mode=args.motion_mode)
    backend = get_backend(args.backend)
    env = backend.make_env("chat", config={"instruction": args.instruction})
    llm = OpenDevLLM(model=args.model, base=args.endpoint)
    if not args.offline and not llm.available:
        print("缺少 OPENDEV_KEY（离线模式加 --offline）")
        return 2

    state = SkillState(env=env)
    history: List[Dict[str, str]] = []

    print("=" * 66)
    print(f"Vbot 对话 | {'离线引擎' if args.offline else llm.model}"
          f"{'' if args.offline else ' @' + args.endpoint} | 输入 q 退出")
    print("=" * 66)

    try:
        env.reset(seed=0)
        if args.say:
            print(f"你: {args.say}")
            if args.offline:
                print(f"狗: {one_turn_offline(env, state, args.say)}")
            else:
                print(f"狗: {one_turn(llm, env, state, history, args.say, max_tools=args.turns)}")
        else:
            while True:
                try:
                    text = input("\n你: ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if not text:
                    continue
                if text.lower() in ("q", "quit", "exit", "退出"):
                    break
                if args.offline:
                    reply = one_turn_offline(env, state, text)
                else:
                    reply = one_turn(llm, env, state, history, text)
                print(f"狗: {reply}")
    finally:
        env.close()

    if args.log:
        with open(args.log, "w", encoding="utf-8") as fh:
            json.dump({"history": history, "env_log": env.log[-50:]},
                      fh, ensure_ascii=False, indent=2, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
