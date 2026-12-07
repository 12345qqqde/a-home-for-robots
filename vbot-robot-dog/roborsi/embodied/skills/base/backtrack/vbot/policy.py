"""记忆：沿长期记忆原路返回（一次只走一步，避免长串动作无人监督）。

args:
    plan: true   可选，只返回完整返回序列不执行
    max_steps: 4 可选，本次最多执行几步

设计：返回序列由 memory.path_back() 生成（转向拆 ≤0.8rad、平移拆 ≤0.28m），
本 skill 只执行前 max_steps 步，剩余给下一次调用继续——
这样每一步都经过 Engineer 复核，符合 RoboRSI 的逐步验证逻辑。
"""
from ..._common import fail, ok, get_env


def dispatch_runtime(state, args):
    try:
        env = get_env(state)
        plan = env.memory.path_back()
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")

    if not plan:
        return fail(state, "记忆里没有可返回的路点（还没有走过）")

    if args.get("plan"):
        return ok(state, plan=plan, count=len(plan), executed=0)

    try:
        max_steps = int(args.get("max_steps", 4) or 4)
    except (TypeError, ValueError):
        max_steps = 4
    max_steps = max(1, min(max_steps, 8))

    sdk = env.sdk
    done, failed = [], []
    for step in plan[:max_steps]:
        tool = step.get("tool")
        a = step.get("args", {})
        try:
            if tool == "turn":
                r = sdk.turn(float(a.get("angle_rad", 0.0)))
            elif tool == "navigate":
                r = sdk.navigate(float(a.get("dx", 0.0)), float(a.get("dy", 0.0)))
            elif tool == "stop":
                sdk.stop()
                r = {"ok": True}
            else:
                r = {"ok": False, "reason": f"unknown {tool}"}
        except Exception as e:
            r = {"ok": False, "reason": f"{type(e).__name__}: {e}"}

        if r.get("ok"):
            env.record(f"backtrack {tool}")
            done.append({"tool": tool, "args": a})
        else:
            failed.append({"tool": tool, "args": a,
                           "reason": r.get("reason") or r.get("reason")})
            # 一步失败就停，不硬闯（可能是记忆与当前环境不一致）
            break

    remaining = max(0, len(plan) - len(done) - len(failed))
    return ok(state,
              executed=len(done), failed=len(failed),
              remaining_steps=remaining,
              done=done, failures=failed)
