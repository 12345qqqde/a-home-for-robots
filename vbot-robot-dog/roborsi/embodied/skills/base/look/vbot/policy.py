"""感知：雷达 5 扇区 + 视觉人数 + 位姿结论。"""
from ..._common import fail, ok, get_sdk


def dispatch_runtime(state, args):
    try:
        sdk = get_sdk(state)
        look = sdk.look()
        pose = sdk.get_pose()
    except Exception as e:
        return fail(state, f"{type(e).__name__}: {e}")

    s = look.get("sectors") or {}
    front = s.get("center")
    left = min([v for v in (s.get("left"), s.get("far_left")) if isinstance(v, (int, float))],
               default=None)
    right = min([v for v in (s.get("right"), s.get("far_right")) if isinstance(v, (int, float))],
                default=None)

    if front is None:
        verdict = "雷达无正前方数据"
    elif front >= 1.00:
        verdict = "前方可通行"
    elif front >= 0.45:
        verdict = "前方偏窄，只能小步"
    else:
        verdict = "前方过近，禁止前进"

    return ok(state,
              sectors=s,
              front_m=front, left_m=left, right_m=right,
              verdict=verdict,
              persons=look.get("persons", 0),
              person_score=look.get("person_score", 0.0),
              posture=pose.get("posture"),
              charging=pose.get("charging"),
              soc_percent=pose.get("soc_percent"))
