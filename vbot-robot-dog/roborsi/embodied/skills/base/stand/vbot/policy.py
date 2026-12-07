"""姿态：站起 / 趴下（官方 set_run_mode MANUAL=0 / lowlevel SAFE_LAYDOWN_SEQUENCE）。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    want = args.get("to", "stand")
    try:
        sdk = get_sdk(state)
        r = sdk.stand() if want == "stand" else sdk.lie_down()
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
    if not r.get("ok"):
        return fail(state, "posture_change_failed", posture=r.get("posture"))
    return ok(state, posture=r.get("posture"))
