import json, time, urllib.request

def get(u, t=12):
    try:
        s = time.time()
        d = json.loads(urllib.request.urlopen(u, timeout=t).read())
        return d, int((time.time() - s) * 1000)
    except Exception as e:
        return {"error": str(e)[:90]}, -1

st, ms = get("http://127.0.0.1:8766/api/state")
print("state ms", ms)
if "error" not in st:
    print("  bms:", json.dumps(st.get("bms"), ensure_ascii=False))
    print("  loco:", json.dumps(st.get("locomotion"), ensure_ascii=False))
    lm = st.get("lidar_meta") or {}
    print("  lidar:", json.dumps(lm, ensure_ascii=False), "fps", st.get("fps"))
else:
    print(" ", st)

a, ms = get("http://127.0.0.1:8766/api/auto")
print("auto ms", ms)
if "error" not in a:
    print("  ", json.dumps({k: a.get(k) for k in
          ("auto", "external", "hz_l0", "hz_l1", "charging", "front_nth",
           "cells_visited", "explored_pct", "path_m", "block", "out")}, ensure_ascii=False))
    print("   vel:", json.dumps(a.get("vel"), ensure_ascii=False))
else:
    print(" ", a)

b, ms = get("http://127.0.0.1:8771/api/brain")
print("brain ms", ms)
if "error" not in b:
    print("  ", json.dumps({k: b.get(k) for k in
          ("running", "ticks", "no_gpt", "err", "fallbacks")}, ensure_ascii=False))
    print("   last:", json.dumps(b.get("last"), ensure_ascii=False))
else:
    print(" ", b)

for u in ("http://127.0.0.1:8900/", "http://127.0.0.1:8901/api/left.jpg"):
    try:
        s = time.time()
        r = urllib.request.urlopen(u, timeout=12)
        n = len(r.read(4096))
        print("OK", u, int((time.time() - s) * 1000), "ms", n, "B(first chunk)")
    except Exception as e:
        print("FAIL", u, str(e)[:80])