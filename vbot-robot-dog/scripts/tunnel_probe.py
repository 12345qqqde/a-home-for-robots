import urllib.request, time, json, socket
def t(u, tmo):
    s=time.time()
    try:
        b=urllib.request.urlopen(u, timeout=tmo).read()
        return "OK %5.2fs %dB %s" % (time.time()-s, len(b), b[:90])
    except Exception as e:
        return "FAIL %5.2fs %s" % (time.time()-s, type(e).__name__)
for u,tm in [("http://127.0.0.1:8766/",5),
             ("http://127.0.0.1:18766/",8),
             ("http://127.0.0.1:18766/api/brief",25),
             ("http://127.0.0.1:18766/api/state",40),
             ("http://127.0.0.1:8900/api/state",8)]:
    print("%-42s %s" % (u.replace("http://127.0.0.1",""), t(u,tm)))
