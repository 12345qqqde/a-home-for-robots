import urllib.request, hashlib, time
base = "http://127.0.0.1:18766"
def get(u):
    with urllib.request.urlopen(u, timeout=8) as r:
        return r.read()
st = get(base + "/api/state")
import json
d = json.loads(st)
print("state bytes", len(st), "hz", d.get("hz"), "cam_meta", d.get("cam_meta"))
seen = []
t0 = time.time(); n = 0; uniq = 0; last = None
while time.time() - t0 < 6:
    b = get(base + "/api/left.jpg"); n += 1
    h = hashlib.md5(b).hexdigest()
    if h != last:
        uniq += 1; last = h
print("left.jpg requests:", n, "unique:", uniq, "req/s:", round(n/6, 1), "uniq/s:", round(uniq/6, 1))