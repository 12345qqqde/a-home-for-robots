import json, math, urllib.request, collections, time
S = json.load(urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=20))
pts = S.get("lidar") or []
print("points:", len(pts))
# 12 x 30deg bins: is it 360 or forward-only?
bins = collections.Counter()
near = collections.Counter()
for p in pts:
    a = math.degrees(math.atan2(p[1], p[0]))
    b = int((a + 180) // 30)
    bins[b] += 1
    if math.hypot(p[0], p[1]) < 0.5:
        near[b] += 1
print("=== angular coverage (30deg bins, -180..180) ===")
for b in range(12):
    lo = -180 + b * 30
    print("  %+4d..%+4d : %4d pts   (<0.5m: %3d)" % (lo, lo + 30, bins[b], near[b]))
print("empty bins:", [(-180 + b * 30) for b in range(12) if bins[b] == 0])

# do near points move between frames while standing still?
def snap():
    s = json.load(urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=20))
    return [(round(p[0], 3), round(p[1], 3)) for p in (s.get("lidar") or [])
            if math.hypot(p[0], p[1]) < 0.5]
a = snap(); time.sleep(2.0); b = snap()
sa, sb = set(a), set(b)
print("=== near(<0.5m) points frame-to-frame, standing still ===")
print("  n_a=%d n_b=%d identical=%d (%.1f%%)" % (len(a), len(b), len(sa & sb),
      100.0 * len(sa & sb) / max(1, len(sa | sb))))