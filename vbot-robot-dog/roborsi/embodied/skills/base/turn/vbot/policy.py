"""运动：原地转向（弧度，正=左）。同样走机械狗自身导航。"""
from ..._common import fail, ok, get_env, get_sdk


def dispatch_runtime(state, args):
    try:
        ang = float(args.get("angle_rad", 0.0))
    except (TypeError, ValueError):
        return fail(state, "angle_rad 必须是数字")
    if abs(ang) > 1.2:
        return fail(state, "单次转向不超过 1.2rad")
    try:
        r = get_sdk(state).turn(ang)
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
    if not r.get("ok"):
        return fail(state, r.get("reason") or "turn_failed",
                    turned_rad=r.get("turned_rad"), target_rad=r.get("target_rad"))
    try:
        get_env(state).record(f"turn {ang:+.2f}")
    except Exception:
        pass
    return ok(state, **{k: v for k, v in r.items() if k != "ok"})
