"""运动：停止（显式归零）。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    try:
        get_sdk(state).stop()
        return ok(state, stopped=True)
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
