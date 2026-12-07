"""运动：让机械狗自身导航栈走到相对目标点（local 帧）。

args: {"dx": 0.3, "dy": 0.0, "yaw": 0.0, "max_xvel": 0.12}
硬限：单步 <=0.30m，正前方 <0.45m 直接拒绝。
"""
from ..._common import fail, ok, get_env, get_sdk


def dispatch_runtime(state, args):
    try:
        dx = float(args.get("dx", 0.0))
        dy = float(args.get("dy", 0.0))
    except (TypeError, ValueError):
        return fail(state, "dx/dy 必须是数字")

    if abs(dx) > 1.0 or abs(dy) > 1.0:
        return fail(state, "单次导航目标超过 1.0m，请拆成小步")

    try:
        r = get_sdk(state).navigate(
            dx, dy,
            yaw=float(args.get("yaw", 0.0) or 0.0),
            max_xvel=float(args.get("max_xvel", 0.12) or 0.12),
        )
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")

    if not r.get("ok"):
        return fail(state, r.get("reason") or "navigate_failed", **{
            k: v for k, v in r.items() if k in ("moved_m", "target_m", "front_m",
                                                "detail", "status", "message")})
    try:
        get_env(state).record(f"navigate dx={dx:.2f} dy={dy:.2f}")
    except Exception:
        pass
    return ok(state, **{k: v for k, v in r.items() if k != "ok"})
