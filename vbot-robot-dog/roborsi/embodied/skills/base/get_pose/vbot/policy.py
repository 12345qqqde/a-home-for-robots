"""状态：里程计位姿 + 姿态 + 电量 + 充电。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    try:
        return ok(state, **get_sdk(state).get_pose())
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
