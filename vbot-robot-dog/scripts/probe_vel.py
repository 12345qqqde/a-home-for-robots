import urllib.request, json
for p in ["/api/help","/api/routes","/api","/api/vel","/api/cmd_vel","/api/twist","/api/move"]:
    try:
        b=urllib.request.urlopen("http://127.0.0.1:8766"+p,timeout=8).read()
        print(p,"->",b[:300])
    except Exception as e: print(p,"->",type(e).__name__,str(e)[:60])
