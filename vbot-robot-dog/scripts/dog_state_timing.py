import urllib.request, time, json
for port in (18766, 8766):
    for i in range(3):
        t=time.time()
        try:
            j=json.loads(urllib.request.urlopen("http://127.0.0.1:%d/api/state"%port, timeout=25).read())
            dt=(time.time()-t)*1000
            print("port %d  #%d  %7.1f ms  lidar=%d posture=%s" % (port,i+1,dt,len(j.get("lidar") or []),(j.get("locomotion") or {}).get("posture")))
        except Exception as e:
            print("port %d  #%d  FAIL %.1fs %s" % (port,i+1,time.time()-t,str(e)[:60]))
