import json, urllib.request, time

def get(u, t=8):
    r = urllib.request.urlopen(u, timeout=t)
    return r.read()

try:
    j = json.loads(get("http://127.0.0.1:8766/api/state"))
    L = j.get("lidar") or []
    print("state: pose=%s lidar_n=%d lidar_meta=%s" % (json.dumps(j.get("pose"))[:80], len(L), json.dumps(j.get("lidar_meta"))[:80]))
    print("  posture=%s sm=%s jpg_age=%.1fs" % ((j.get("locomotion") or {}).get("posture"),
                                                 (j.get("slam") or {}).get("state_name"),
                                                 time.time() - (j.get("stamp") or 0)))
    print("  errs=%s" % (j.get("errors")))
except Exception as e:
    print("state FAIL", str(e)[:100])

for u in ["http://127.0.0.1:8766/api/mapmeta", "http://127.0.0.1:8766/api/map"]:
    try:
        d = get(u, 8)
        print(u.split("/")[-1], "200", len(d), d[:100])
    except Exception as e:
        print(u.split("/")[-1], "FAIL", str(e)[:90])
