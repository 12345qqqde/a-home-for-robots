import urllib.request, time, socket
def probe(url, nbytes=4000, tmo=8):
    t=time.time()
    try:
        r=urllib.request.urlopen(url, timeout=tmo)
        ct=r.headers.get("Content-Type","?")
        got=b""
        while len(got)<nbytes and time.time()-t<tmo:
            c=r.read(512)
            if not c: break
            got+=c
        return "OK %.2fs ct=%s bytes=%d head=%r" % (time.time()-t, ct, len(got), got[:60])
    except Exception as e:
        return "FAIL %.2fs %s" % (time.time()-t, type(e).__name__+": "+str(e)[:70])
for u in ["http://127.0.0.1:8901/api/left.mjpg",
          "http://127.0.0.1:8901/api/right.mjpg",
          "http://127.0.0.1:8901/api/depth.mjpg",
          "http://127.0.0.1:8900/api/left.mjpg",
          "http://127.0.0.1:8901/api/left.jpg",
          "http://127.0.0.1:8900/api/state"]:
    print("%-46s %s" % (u.replace("http://127.0.0.1",""), probe(u)))
