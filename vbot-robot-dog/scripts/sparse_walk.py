# -*- coding: utf-8 -*-
"""最笨也最直接的策略：往激光雷达点最少的方向走。
点少 = 那边空旷/没扫过 = 该去。全程本地反应式，不调 GPT，不等推理。
每拍：12 扇区统计点数 -> 选最空且够安全的扇区 -> 转过去 -> 前进。
"""
import json, math, sys, time, urllib.request

DOG = "http://127.0.0.1:8766"
MIS = "http://127.0.0.1:8770"
SELF_R = 0.45          # 小于这个距离全是狗自己的头/腿
SAFE_MIN = 0.70        # 扇区最近障碍小于这个就不许往那走
STEP_M = 0.40
NSECT = 12
MAX_STEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 30
FWD = sys.argv[2] if len(sys.argv) > 2 else "x"   # 机体前向轴，x 或 y


def g(u, t=30):
    return json.loads(urllib.request.urlopen(u, timeout=t).read())


def post(u, o, t=40):
    r = urllib.request.Request(u, data=json.dumps(o).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def sectors(lidar):
    """返回 12 扇区：点数、最近距离、中心角（相对机体前向，正=左转）。"""
    buckets = [{"n": 0, "min": 99.0} for _ in range(NSECT)]
    for p in lidar:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = float(p[0]), float(p[1])
        d = math.hypot(x, y)
        if not (SELF_R < d < 30):
            continue
        ang = math.atan2(y, x) if FWD == "x" else math.atan2(x, y)
        # 归一到 [-pi,pi)，0 = 正前方
        idx = int(((ang + math.pi / NSECT) % (2 * math.pi)) / (2 * math.pi / NSECT))
        idx %= NSECT
        b = buckets[idx]
        b["n"] += 1
        b["min"] = min(b["min"], d)
    out = []
    for i, b in enumerate(buckets):
        a = i * 2 * math.pi / NSECT
        if a > math.pi:
            a -= 2 * math.pi
        out.append({"i": i, "ang": round(a, 3), "n": b["n"],
                    "min": round(b["min"], 2) if b["min"] < 99 else None})
    return out


def move_goal(dist):
    return {"source": "robot_dog", "input_type": "DagPresetRef",
            "input": {"relative_path": "atom/move_param.json", "template_args": [
                {"name": "task_id", "value_json": json.dumps("ex_%d" % int(time.time() * 1000))},
                {"name": "base_action_task", "value_json": json.dumps("base_action.MOVE_FORWARD")},
                {"name": "distance_m", "value_json": json.dumps(round(dist, 2))},
                {"name": "tts", "value_json": json.dumps("confirm")}]}}


def turn_goal(ang):
    a = max(-1.0, min(1.0, ang))
    return {"source": "robot_dog", "input_type": "DagPresetRef",
            "input": {"relative_path": "atom/rotate_param.json", "template_args": [
                {"name": "task_id", "value_json": json.dumps("ex_%d" % int(time.time() * 1000))},
                {"name": "angle_rad", "value_json": json.dumps(round(a, 3))},
                {"name": "tts", "value_json": json.dumps("confirm")}]}}


st = g(DOG + "/api/state")
print("lidar_meta:", json.dumps(st.get("lidar_meta"), ensure_ascii=False)[:200])
b = st.get("bms") or {}
print("charging=%s soc=%s posture=%s  前向轴=%s" % (
    b.get("charging"), b.get("soc"), (st.get("locomotion") or {}).get("posture"), FWD))
if b.get("charging"):
    print("!! 还在充电，固件禁止动作，退出")
    sys.exit(1)

last_turn = False
for step in range(1, MAX_STEPS + 1):
    try:
        st = g(DOG + "/api/state")
    except Exception as e:
        print("[%02d] 取状态失败 %s，2s 重试" % (step, type(e).__name__))
        time.sleep(2)
        continue
    if (st.get("bms") or {}).get("charging"):
        print("[%02d] 充电线插上了，停" % step)
        break
    sec = sectors(st.get("lidar") or [])
    pose = st.get("pose") or {}
    # 候选：够安全的扇区里挑点数最少的（点少=空旷=没去过）
    ok = [s for s in sec if s["min"] is not None and s["min"] >= SAFE_MIN]
    if not ok:
        ok = [s for s in sec if s["min"] is not None]
    if not ok:
        print("[%02d] 全扇区无回波，停" % step)
        break
    ok.sort(key=lambda s: (s["n"], -s["min"]))
    best = ok[0]
    tbl = " ".join("%d:%d/%s" % (s["i"], s["n"], s["min"]) for s in sec)
    print("[%02d] pose(%.2f,%.2f) yaw=%.2f | %s" % (
        step, pose.get("x", 0), pose.get("y", 0), pose.get("yaw", 0), tbl))
    print("     -> 选扇区%d 角度%+.2frad 点数%d 净空%s" % (
        best["i"], best["ang"], best["n"], best["min"]))

    # 只在前方 ±90° 里挑，避免掉头打转
    front = [s for s in ok if abs(s["ang"]) <= 1.60]
    if front:
        best = front[0]
    # 上一拍刚转过 => 这拍只要大致朝空地就走，不再追最空扇区（否则会原地打转）
    go_fwd = abs(best["ang"]) <= 0.30 or (last_turn and abs(best["ang"]) < 0.75)
    if not go_fwd:
        goal, tag = turn_goal(best["ang"]), "turn %+.2f" % best["ang"]
        last_turn = True
    else:
        clear = sec[0]["min"] or 1.0
        d = min(STEP_M, max(0.15, clear - 0.30))
        goal, tag = move_goal(d), "fwd %.2fm" % d
        last_turn = False
    p0 = pose
    t0 = time.time()
    try:
        r = post(MIS + "/api/action", {"goal": goal, "timeout": 10})
        p1 = (g(DOG + "/api/state").get("pose") or {})
        moved = math.hypot(p1.get("x", 0) - p0.get("x", 0), p1.get("y", 0) - p0.get("y", 0))
        dyaw = p1.get("yaw", 0) - p0.get("yaw", 0)
        print("     %s -> %s %.1fs 位移%.3fm 转%+.3frad" % (
            tag, r.get("status"), time.time() - t0, moved, dyaw))
        if not r.get("ok"):
            print("     detail:", str(r.get("wait") or r.get("send"))[-160:])
    except Exception as e:
        print("     动作异常", type(e).__name__, str(e)[:100])
    time.sleep(0.6)
print("=== 结束 ===")