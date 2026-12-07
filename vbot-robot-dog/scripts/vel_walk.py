# -*- coding: utf-8 -*-
"""连续速度直驱：狗边走边看，不再「走一步等十秒」。
每 0.35s 读一次雷达 -> 算最空方向 -> 直接改 vx/wz。全程不停车。
"""
import json, math, sys, time, urllib.request

DOG = "http://127.0.0.1:8766"
SELF_R = 0.45
NSECT = 12
VX = float(sys.argv[1]) if len(sys.argv) > 1 else 0.20
SECS = float(sys.argv[2]) if len(sys.argv) > 2 else 25.0
STOP_D = 0.55          # 正前方小于这个就减速/转
FWD = "x"


def g(u, t=12):
    return json.loads(urllib.request.urlopen(u, timeout=t).read())


def post(u, o, t=12):
    r = urllib.request.Request(u, data=json.dumps(o).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def sect(lidar):
    b = [{"n": 0, "min": 99.0} for _ in range(NSECT)]
    for p in lidar:
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            continue
        x, y = float(p[0]), float(p[1])
        d = math.hypot(x, y)
        if not (SELF_R < d < 30):
            continue
        a = math.atan2(y, x) if FWD == "x" else math.atan2(x, y)
        i = int(((a + math.pi / NSECT) % (2 * math.pi)) / (2 * math.pi / NSECT)) % NSECT
        b[i]["n"] += 1
        b[i]["min"] = min(b[i]["min"], d)
    out = []
    for i, v in enumerate(b):
        a = i * 2 * math.pi / NSECT
        if a > math.pi:
            a -= 2 * math.pi
        out.append({"i": i, "ang": a, "n": v["n"],
                    "min": v["min"] if v["min"] < 99 else 9.9})
    return out


st = g(DOG + "/api/state")
if (st.get("bms") or {}).get("charging"):
    print("!! 充电中，固件禁止动作")
    sys.exit(1)
print("posture=%s  目标 vx=%.2f m/s  跑 %.0fs" % (
    (st.get("locomotion") or {}).get("posture"), VX, SECS))

# 先量一次 /api/vel 的往返延迟
t0 = time.time()
r = post(DOG + "/api/vel", {"vx": 0.0, "wz": 0.0})
print("首次 /api/vel 建发布器: %.0f ms  %s" % ((time.time() - t0) * 1000, r))
t0 = time.time()
r = post(DOG + "/api/vel", {"vx": VX, "wz": 0.0})
print("改速度往返: %.0f ms  %s" % ((time.time() - t0) * 1000, r))

p_start = g(DOG + "/api/state").get("pose") or {}
t_end = time.time() + SECS
lat = []
n = 0
try:
    while time.time() < t_end:
        tic = time.time()
        try:
            st = g(DOG + "/api/state", t=8)
        except Exception as e:
            print("  状态读取失败", type(e).__name__)
            continue
        if (st.get("bms") or {}).get("charging"):
            print("充电线插上，停")
            break
        s = sect(st.get("lidar") or [])
        pose = st.get("pose") or {}
        front = s[0]["min"]
        # 前方 ±90° 里挑点最少（最空）的扇区
        cand = [x for x in s if abs(x["ang"]) <= 1.6 and x["min"] > STOP_D]
        if not cand:
            cand = [x for x in s if abs(x["ang"]) <= 1.6]
        cand.sort(key=lambda x: (x["n"], -x["min"]))
        best = cand[0] if cand else s[0]
        # 比例控制：偏角越大转越快；前方越近走越慢
        wz = max(-0.55, min(0.55, 0.9 * best["ang"]))
        vx = VX if front > 0.9 else (VX * 0.5 if front > STOP_D else 0.0)
        if front <= STOP_D:
            wz = 0.55 if best["ang"] >= 0 else -0.55
        tic2 = time.time()
        post(DOG + "/api/vel", {"vx": round(vx, 3), "wz": round(wz, 3)})
        lat.append((time.time() - tic2) * 1000)
        n += 1
        if n % 3 == 1:
            print("[%4.1fs] pose(%+.2f,%+.2f) yaw%+.2f front%.2f -> 扇区%d(%+.2frad,n=%d) vx%.2f wz%+.2f" % (
                SECS - (t_end - time.time()), pose.get("x", 0), pose.get("y", 0),
                pose.get("yaw", 0), front, best["i"], best["ang"], best["n"], vx, wz))
        time.sleep(max(0.0, 0.35 - (time.time() - tic)))
finally:
    post(DOG + "/api/vel/stop", {})
    time.sleep(0.8)
    p_end = g(DOG + "/api/state").get("pose") or {}
    d = math.hypot(p_end.get("x", 0) - p_start.get("x", 0),
                   p_end.get("y", 0) - p_start.get("y", 0))
    print("\n=== 收尾 ===")
    print("控制拍数 %d  /api/vel 平均往返 %.0f ms  最大 %.0f ms" % (
        n, sum(lat) / max(1, len(lat)), max(lat) if lat else 0))
    print("净位移 %.3f m（起点 %.2f,%.2f -> 终点 %.2f,%.2f）" % (
        d, p_start.get("x", 0), p_start.get("y", 0),
        p_end.get("x", 0), p_end.get("y", 0)))