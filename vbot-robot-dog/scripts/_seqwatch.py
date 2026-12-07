import urllib.request, json, time
base = "http://127.0.0.1:8900"
for i in range(5):
    s = json.load(urllib.request.urlopen(base + "/api/state", timeout=20))
    print("t+%d seq=%s pts=%s fps=%s nsamples=%s lidar=%s lat=%s gone=%s dec=%s static=%s err=%s"
          % (i, s.get("seq"), s.get("points"), s.get("fps"), s.get("nsamples"),
             s.get("lidar"), s.get("latency_ms"), s.get("gone_seq"), s.get("decayed"),
             s.get("static_pts"), (s.get("errors") or [None])[-1]))
    time.sleep(1.5)
