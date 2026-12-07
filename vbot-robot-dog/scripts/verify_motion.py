# -*- coding: utf-8 -*-
"""独立核验：狗到底有没有物理移动。
pose 来自 SLAM（operation_mode=1 纯里程计，num_keyframes=0），可能失真；
所以改用**激光雷达自身**做尺子：狗机体坐标系下前/后/左/右四个扇区的最近障碍距离。
真前进 0.4m ⇒ 前扇区距离 -0.4、后扇区 +0.4。这套判据完全不依赖 SLAM。"""
import json, math, time, urllib.request

DOG = "http://127.0.0.1:8766"
MISSION = "http://127.0.0.1:8770"


def get(u, t=20):
    return json.loads(urllib.request.urlopen(u, timeout=t).read())


def post(u, obj, t=30):
    r = urllib.request.Request(u, data=json.dumps(obj).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def sectors(lidar):
    """lidar 点 -> 机体四扇区最近距离（米）。自动识别 [x,y,z,...] 或 [ang,range,...]。"""
    pts = []
    for p in lidar:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        a, b = float(p[0]), float(p[1])
        if len(p) >= 3 and abs(a) < 60 and abs(b) < 60:
            x, y = a, b                       # 直角坐标
        else:
            x, y = b * math.cos(a), b * math.sin(a)   # 极坐标
        if 0.45 < math.hypot(x, y) < 30:      # <0.45m 全是狗自己的头/腿回波，必须剔除
            pts.append((x, y))
    out = {}
    for name, cx, cy in (("front", 1, 0), ("rear", -1, 0), ("left", 0, 1), ("right", 0, -1)):
        best = None
        for x, y in pts:
            d = math.hypot(x, y)
            dot = (x * cx + y * cy) / d
            if dot > 0.9239:                  # ±22.5°扇区
                if best is None or d < best:
                    best = d
        out[name] = round(best, 3) if best else None
    out["n"] = len(pts)
    return out


st = get(DOG + "/api/state")
print("state keys:", list(st.keys()))
lid = st.get("lidar") or []
print("lidar n=%d  sample=%s" % (len(lid), lid[:2]))
print("locomotion:", st.get("locomotion"))
print("pose:", st.get("pose"))

s0 = sectors(lid)
p0 = st.get("pose") or {}
print("\n[T0] 扇区最近距离:", s0)

clear = s0.get("front")
if clear is not None and clear < 0.75:
    print("!! 前方净空 %.2fm < 0.75m，不做前进，改原地转 30° 核验" % clear)
    mode = "turn"
else:
    mode = "fwd"

goal = None
if mode == "fwd":
    want = min(0.4, max(0.15, (clear or 1.0) - 0.35))
    tid = "verify_%d" % int(time.time() * 1000)
    goal = {"source": "robot_dog", "input_type": "DagPresetRef",
            "input": {"relative_path": "atom/move_param.json", "template_args": [
                {"name": "task_id", "value_json": json.dumps(tid)},
                {"name": "base_action_task", "value_json": json.dumps("base_action.MOVE_FORWARD")},
                {"name": "distance_m", "value_json": json.dumps(round(want, 2))},
                {"name": "tts", "value_json": json.dumps("confirm")}]}}
    print("\n>>> 下发前进 %.2fm" % want)
else:
    want = 0.52
    tid = "verify_%d" % int(time.time() * 1000)
    goal = {"source": "robot_dog", "input_type": "DagPresetRef",
            "input": {"relative_path": "atom/rotate_param.json", "template_args": [
                {"name": "task_id", "value_json": json.dumps(tid)},
                {"name": "angle_rad", "value_json": json.dumps(want)},
                {"name": "tts", "value_json": json.dumps("confirm")}]}}
    print("\n>>> 下发原地转 %.2frad" % want)

t0 = time.time()
try:
    r = post(MISSION + "/api/action", {"goal": goal, "timeout": 10}, t=30)
    print("动作返回 ok=%s status=%s 耗时%.1fs" % (r.get("ok"), r.get("status"), time.time() - t0))
    print("  detail:", str(r.get("wait") or r.get("send"))[:200])
except Exception as e:
    print("动作异常:", type(e).__name__, str(e)[:150])

time.sleep(1.2)
st1 = get(DOG + "/api/state")
s1 = sectors(st1.get("lidar") or [])
p1 = st1.get("pose") or {}
print("\n[T1] 扇区最近距离:", s1)

dp = math.hypot(p1.get("x", 0) - p0.get("x", 0), p1.get("y", 0) - p0.get("y", 0))
dyaw = abs(p1.get("yaw", 0) - p0.get("yaw", 0))
print("\n=== 判据 ===")
print("SLAM 说：位移 %.3fm  转向 %.3frad" % (dp, dyaw))
for k in ("front", "rear", "left", "right"):
    a, b = s0.get(k), s1.get(k)
    if a is not None and b is not None:
        print("  %-5s %.3f -> %.3f  Δ=%+.3f m" % (k, a, b, b - a))
    else:
        print("  %-5s %s -> %s  (无回波)" % (k, a, b))
print("\n提示：前进真发生 ⇒ front 明显变小、rear 变大；两者都几乎不变 ⇒ 腿在原地空转。")