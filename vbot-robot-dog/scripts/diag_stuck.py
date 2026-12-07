"""诊断两件事：
1) 0.45~0.70m 的点到底是狗自己还是真障碍？看 z 分布 + 角度分布 + 静止性
2) 发 vx=0.25 之后狗到底动没动？用 pose 和雷达扇区两把尺子同时量
"""
import collections, json, math, sys, time, urllib.request

D = "http://127.0.0.1:8766"


def g(p, t=8):
    return json.loads(urllib.request.urlopen(D + p, timeout=t).read())


def post(p, o=None, t=15):
    r = urllib.request.Request(D + p, data=json.dumps(o or {}).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def pts(st):
    out = []
    for p in st.get("lidar") or []:
        if isinstance(p, (list, tuple)) and len(p) >= 3:
            out.append((float(p[0]), float(p[1]), float(p[2])))
    return out


print("=== 1) 近场点解剖 ===")
st = g("/api/state")
P = pts(st)
print("总点数", len(P))
bands = [(0.0, 0.35), (0.35, 0.45), (0.45, 0.55), (0.55, 0.70), (0.70, 1.0), (1.0, 2.0)]
for lo, hi in bands:
    sel = [(x, y, z) for x, y, z in P if lo <= math.hypot(x, y) < hi]
    if not sel:
        print("  %.2f~%.2fm : 0 点" % (lo, hi))
        continue
    zs = sorted(z for _, _, z in sel)
    angs = [math.degrees(math.atan2(y, x)) for x, y, _ in sel]
    hb = collections.Counter(int(a // 30) * 30 for a in angs)
    print("  %.2f~%.2fm : %4d 点  z[min/中/max]=%.3f/%.3f/%.3f  角度桶=%s" % (
        lo, hi, len(sel), zs[0], zs[len(zs) // 2], zs[-1],
        dict(sorted(hb.items()))))

print("\n静止性：两帧之间同一近点的位移（自身回波应该几乎不动）")
time.sleep(0.4)
P2 = pts(g("/api/state"))
near1 = sorted((x, y, z) for x, y, z in P if 0.40 < math.hypot(x, y) < 0.60)
near2 = sorted((x, y, z) for x, y, z in P2 if 0.40 < math.hypot(x, y) < 0.60)
print("  帧1 近点数=%d  帧2 近点数=%d" % (len(near1), len(near2)))
if near1 and near2:
    ds = []
    for a in near1[:40]:
        best = min((math.dist(a, b) for b in near2), default=9)
        ds.append(best)
    ds.sort()
    print("  最近邻位移中位数 %.4f m （<0.02 = 随机身走 = 自身回波）" % ds[len(ds) // 2])

print("\n=== 2) 发速度后到底动没动 ===")
st = g("/api/state")
p0 = st.get("pose") or {}
print("起点 (%.3f, %.3f) yaw=%.3f posture=%s motion=%s charging=%s" % (
    p0.get("x", 0), p0.get("y", 0), p0.get("yaw", 0),
    (st.get("locomotion") or {}).get("posture"),
    (st.get("locomotion") or {}).get("motion"),
    (st.get("bms") or {}).get("charging")))
print("当前 auto:", json.dumps({k: v for k, v in g("/api/auto").items()
                                if k in ("auto", "external", "out", "block")}, ensure_ascii=False))

r = post("/api/vel", {"vx": 0.25, "vy": 0.0, "wz": 0.0})
print("下发:", json.dumps(r, ensure_ascii=False))
t0 = time.time()
hist = []
while time.time() - t0 < 6.0:
    st = g("/api/state")
    po = st.get("pose") or {}
    lo = st.get("locomotion") or {}
    a = g("/api/auto")
    P3 = pts(st)
    fr = min((math.hypot(x, y) for x, y, z in P3
              if math.hypot(x, y) > 0.45 and math.hypot(x, y) and x / math.hypot(x, y) > 0.9239),
             default=9.9)
    hist.append((time.time() - t0, po.get("x", 0), po.get("y", 0), lo.get("motion"),
                 a.get("out"), fr, a.get("block", {}).get("front", 0)))
    time.sleep(0.5)
post("/api/vel/stop")
for h in hist:
    print("  t=%.1f pose(%+.3f,%+.3f) motion=%-8s out=%s 前%.2f front闸=%d" % h)
p1 = g("/api/state").get("pose") or {}
print("净位移 %.3f m" % math.hypot(p1.get("x", 0) - p0.get("x", 0),
                                  p1.get("y", 0) - p0.get("y", 0)))
print("\nlocomotion 全量:", json.dumps(g("/api/state").get("locomotion"), ensure_ascii=False))