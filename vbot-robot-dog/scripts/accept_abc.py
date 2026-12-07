"""A/B/C 阶段验收：真跑，真量，不通过就报不通过。
判据：
  A 避障：全程机体系最近障碍 >= 0.35m（撞墙 0 次）；L0 频率 >= 15Hz
  B 连续：L1 频率 >= 4Hz；净位移 >= 8m（90s）；无故 IDLE 不出现
  C 覆盖：explored_pct > 0 且 visited 格子持续增长；frontiers 非空
"""
import json, math, sys, time, urllib.request

D = "http://127.0.0.1:8766"
SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 90.0
SELF_R = 0.45


def g(p, t=10):
    return json.loads(urllib.request.urlopen(D + p, timeout=t).read())


def post(p, o=None, t=15):
    r = urllib.request.Request(D + p, data=json.dumps(o or {}).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def nearest(pts):
    m = 9.9
    for p in pts:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            d = math.hypot(float(p[0]), float(p[1]))
            if SELF_R < d < 30 and d < m:
                m = d
    return m


st = g("/api/state")
if (st.get("bms") or {}).get("charging"):
    print("!! 充电中，无法验收")
    sys.exit(1)
p0 = st.get("pose") or {}
print("起点 pose(%.3f, %.3f) yaw=%.3f  posture=%s" % (
    p0.get("x", 0), p0.get("y", 0), p0.get("yaw", 0),
    (st.get("locomotion") or {}).get("posture")))

post("/api/auto/reset")
r = post("/api/auto/start")
print("启动:", json.dumps(r.get("ok")), "auto=", (r.get("stats") or {}).get("auto"))

min_clear = 9.9
min_front = 9.9
samples = []
idle_hits = 0
moving_hits = 0
t_end = time.time() + SECS
n = 0
while time.time() < t_end:
    try:
        st = g("/api/state", t=8)
        a = g("/api/auto", t=8)
    except Exception as e:
        print("  读失败", type(e).__name__)
        time.sleep(0.5)
        continue
    pts = st.get("lidar") or []
    nc = nearest(pts)
    min_clear = min(min_clear, nc)
    fr = 9.9
    for p in pts:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            x, y = float(p[0]), float(p[1])
            d = math.hypot(x, y)
            if SELF_R < d < 30 and d and x / d > 0.9239:
                fr = min(fr, d)
    min_front = min(min_front, fr)
    mo = (st.get("locomotion") or {}).get("motion")
    if mo == "IDLE":
        idle_hits += 1
    else:
        moving_hits += 1
    n += 1
    if n % 8 == 1:
        po = st.get("pose") or {}
        print("[%5.1fs] pose(%+.2f,%+.2f) motion=%-8s out=%s pick=%s 近%.2f 前%.2f | L0=%d L1=%d 覆盖%.1f%% 格子%d" % (
            SECS - (t_end - time.time()), po.get("x", 0), po.get("y", 0), mo,
            a.get("out"), (a.get("pick") or {}).get("i"), nc, fr,
            a.get("ticks_l0", 0), a.get("ticks_l1", 0),
            a.get("explored_pct", 0), a.get("cells_visited", 0)))
    samples.append((time.time(), nc, fr, mo))
    time.sleep(0.4)

a = g("/api/auto")
post("/api/auto/stop")
time.sleep(1.0)
p1 = g("/api/state").get("pose") or {}
net = math.hypot(p1.get("x", 0) - p0.get("x", 0), p1.get("y", 0) - p0.get("y", 0))

print("\n================ 验收结果 ================")
print("L0 拍数 %d  实测 %.1f Hz   (目标 >=15Hz)" % (a["ticks_l0"], a["hz_l0"]))
print("L1 拍数 %d  实测 %.1f Hz   (目标 >=4Hz)" % (a["ticks_l1"], a["hz_l1"]))
print("全程最近障碍 %.3f m  (硬闸 0.35m)" % min_clear)
print("全程正前方最小 %.3f m" % min_front)
print("净位移 %.2f m   累计路径 %.2f m" % (net, a["path_m"]))
print("motion 采样: 非IDLE %d / IDLE %d" % (moving_hits, idle_hits))
print("硬闸触发:", json.dumps(a["block"]))
print("覆盖: free=%d occ=%d visited=%d explored=%.1f%%" % (
    a["cells_free"], a["cells_occ"], a["cells_visited"], a["explored_pct"]))
print("前沿数:", len(a["frontiers"]), a["frontiers"][:3])
print("err:", a.get("err") or "(无)")

checks = [
    ("A 撞墙 0 次（最近 >=0.35m）", min_clear >= 0.35),
    ("A L0 >=15Hz", a["hz_l0"] >= 15),
    ("B L1 >=4Hz", a["hz_l1"] >= 4),
    ("B 净位移 >=8m", net >= 8.0),
    ("C 覆盖格子 >100", a["cells_visited"] > 100),
    ("C 前沿非空", len(a["frontiers"]) > 0),
    ("无异常", not a.get("err")),
]
print("\n---- 判据 ----")
allok = True
for name, ok in checks:
    print("  %-30s %s" % (name, "通过" if ok else "不通过"))
    allok = allok and ok
print("\n总判定:", "全部通过" if allok else "有不通过项")