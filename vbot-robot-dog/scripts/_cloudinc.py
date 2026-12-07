import urllib.request, struct, time, json
base = "http://127.0.0.1:8900"
def head(since):
    t0 = time.time()
    buf = urllib.request.urlopen(base + "/api/cloud?since=%d" % since, timeout=60).read()
    dt = time.time() - t0
    magic, seq, n, full = struct.unpack("<4sIIB", buf[:13])
    return dict(since=since, seq=seq, n=n, full=full, bytes=len(buf), ms=int(dt*1000))
# 模拟前端：拿着上一次的 seq 再来
a = head(0)
print("full-first", a)
time.sleep(1.2)
b = head(a["seq"])
print("incremental ", b)
time.sleep(1.2)
c = head(b["seq"])
print("incremental2", c)
time.sleep(1.2)
old = head(max(0, c["seq"] - 40))
print("lagging-40  ", old)
meta = json.load(urllib.request.urlopen(base + "/api/state", timeout=15))
print("server seq now", meta.get("seq"), "points", meta.get("points"))
