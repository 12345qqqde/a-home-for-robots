import urllib.request, hashlib, time
base = "http://127.0.0.1:18769"
seen = [] ; t0 = time.time(); n = 0
while time.time() - t0 < 4:
    b = urllib.request.urlopen(base + "/api/left.jpg", timeout=5).read()
    n += 1; seen.append(hashlib.md5(b).hexdigest())
print("calls", n, "unique", len(set(seen)), "rate", round(n/4,1), "uniq/s", round(len(set(seen))/4,1))
# MJPEG framing test
r = urllib.request.urlopen(base + "/api/left.mjpg", timeout=5)
buf = b""; t0 = time.time()
while time.time() - t0 < 2:
    buf += r.read(4096)
print("mjpg bytes/2s", len(buf), "parts", buf.count(b"--frame"))