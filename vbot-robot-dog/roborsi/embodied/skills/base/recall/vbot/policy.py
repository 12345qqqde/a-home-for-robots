"""记忆：查询长期雷达空间记忆。

args:
    near: [x, y]   可选，查这个位置附近曾记录到什么
    radius: 0.5    可选，near 的搜索半径
    changes: true  可选，返回环境变化（雷达前后对比）
    narrow: 3      可选，返回最窄的几个位置
    n: 12          可选，返回最近多少条
"""
from ..._common import fail, ok, get_env


def dispatch_runtime(state, args):
    try:
        env = get_env(state)
        mem = env.memory
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")

    out = {"summary": mem.summary()}

    near = args.get("near")
    if isinstance(near, (list, tuple)) and len(near) >= 2:
        try:
            r = float(args.get("radius", 0.5) or 0.5)
            hits = mem.near(float(near[0]), float(near[1]), r)
            out["near"] = [w.to_dict() for w in hits[:10]]
            out["near_query"] = {"x": near[0], "y": near[1], "radius": r,
                                 "count": len(hits)}
        except (TypeError, ValueError):
            return fail(state, "near 必须是 [x, y] 数字")

    if args.get("changes"):
        out["env_changes"] = mem.env_changes()[:10]

    if args.get("narrow"):
        try:
            out["narrowest"] = mem.narrowest(n=int(args["narrow"]))
        except (TypeError, ValueError):
            pass

    n = args.get("n")
    if n:
        try:
            out["recent"] = [w.to_dict() for w in mem.history(int(n))]
        except (TypeError, ValueError):
            pass

    return ok(state, **out)
