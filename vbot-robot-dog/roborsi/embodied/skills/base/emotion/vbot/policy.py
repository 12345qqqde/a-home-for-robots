"""交互：屏幕表情 + 耳灯。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    try:
        eid = int(args.get("emotion_id", 19))
    except (TypeError, ValueError):
        return fail(state, "emotion_id 必须是整数")
    dur = int(args.get("duration_ms", 2500) or 2500)
    rgb = args.get("ear_light")
    try:
        sdk = get_sdk(state)
        r1 = sdk.emotion(eid, dur)
        r2 = {}
        if isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
            r2 = sdk.ear_light(int(rgb[0]), int(rgb[1]), int(rgb[2]))
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
    if not r1.get("ok"):
        return fail(state, "emotion_failed", emotion_id=eid)
    return ok(state, emotion_id=eid, ear_light=bool(r2.get("ok")))
