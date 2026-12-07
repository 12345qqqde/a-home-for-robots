"""交互：语音播报（mode=1 TTS / 0 预置音效）。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    text = str(args.get("text", "")).strip()
    if not text:
        return fail(state, "text 不能为空")
    try:
        r = get_sdk(state).speak(text, mode=int(args.get("mode", 1)))
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")
    return (ok(state, spoke=text) if r.get("ok")
            else fail(state, "speak_failed", spoke=text))
