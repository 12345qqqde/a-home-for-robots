import urllib.request, time, json
for u in ["http://127.0.0.1:8766/api/state","http://127.0.0.1:8766/api/state"]:
    s=time.time()
    try:
        j=json.loads(urllib.request.urlopen(u,timeout=15).read())
        print("state %.3fs lidar=%d" % (time.time()-s, len(j.get("lidar") or [])))
    except Exception as e: print("FAIL", type(e).__name__)
s=time.time()
try:
    r=urllib.request.Request("http://127.0.0.1:8766/api/vel",data=json.dumps({"vx":0.0,"wz":0.0}).encode(),headers={"Content-Type":"application/json"})
    print("vel %.0fms %s" % ((time.time()-s)*1000, urllib.request.urlopen(r,timeout=20).read()[:150]))
except Exception as e: print("vel FAIL", type(e).__name__, str(e)[:80])
