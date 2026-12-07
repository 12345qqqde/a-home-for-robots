import json, math, os, sys, urllib.request
d = json.loads(urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=20).read())
pts = d.get("lidar") or []
print("HEADLESS " + json.dumps({
    "n": len(pts),
    "meta": d.get("lidar_meta"),
    "ts_lidar": (d.get("ts") or {}).get("lidar"),
    "posture": (d.get("locomotion") or {}).get("posture"),
    "soc": (d.get("bms") or {}).get("soc"),
}, ensure_ascii=False))
if not pts:
    sys.exit(0)
import collections
buckets = collections.Counter()
near = []
for p in pts:
    x, y = p[0], p[1]
    r = math.hypot(x, y)
    a = math.degrees(math.atan2(y, x))
    buckets["%s_%s" % (int(r // 0.5) * 0.5, "F" if abs(a) < 22.5 else ("R" if abs(a) > 140 else "S"))] += 1
    if r < 1.0:
        near.append((round(r, 3), round(a, 1), round(p[2], 2)))
near.sort()
print("HEADLESS " + json.dumps({"nearest20": near[:20], "near_total": len(near)}, ensure_ascii=False))
print("HEADLESS " + json.dumps({"buckets": dict(sorted(buckets.items()))}, ensure_ascii=False))
z = [p[2] for p in pts]
z.sort()
print("HEADLESS " + json.dumps({"z_min": z[0], "z_p10": z[len(z)//10], "z_med": z[len(z)//2],
                                "z_p90": z[len(z)*9//10], "z_max": z[-1]}, ensure_ascii=False))