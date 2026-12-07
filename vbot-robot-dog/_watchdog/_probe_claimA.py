import json, urllib.request

for name, url in [("8766/state", "http://127.0.0.1:8766/api/state"),
                  ("8766/left", "http://127.0.0.1:8766/api/left.jpg"),
                  ("8766/mapmeta", "http://127.0.0.1:8766/api/mapmeta")]:
    try:
        r = urllib.request.urlopen(url, timeout=5)
        d = r.read()
        if url.endswith("state"):
            j = json.loads(d)
            L = j.get("lidar") or []
            print(name, "200 bytes=%d" % len(d),
                  "pose=", json.dumps(j.get("pose"))[:60],
                  "lidar_n=", len(L),
                  "posture=", (j.get("locomotion") or {}).get("posture"),
                  "sm=", (j.get("slam") or {}).get("state_name"))
        else:
            print(name, "200 bytes=%d" % len(d), d[:80])
    except Exception as e:
        print(name, "FAIL", str(e)[:90])

try:
    import skimage
    print("skimage", skimage.__version__)
except Exception as e:
    print("skimage FAIL", e)
