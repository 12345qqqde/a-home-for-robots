import urllib.request, time, json
for port in (8766, 18766):
    for i in range(2):
        s=time.time()
        try:
            j=json.loads(urllib.request.urlopen("http://127.0.0.1:%d/api/state"%port, timeout=45).read())
            print("port %-5d #%d  %6.2fs  lidar=%d" % (port,i+1,time.time()-s,len(j.get("lidar") or [])))
        except Exception as e:
            print("port %-5d #%d  FAIL %.2fs %s" % (port,i+1,time.time()-s,type(e).__name__))
