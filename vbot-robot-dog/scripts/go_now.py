import urllib.request, json, time
def g(u,t=30): return json.loads(urllib.request.urlopen(u,timeout=t).read())
def p(u,o,t=40):
    r=urllib.request.Request(u,data=json.dumps(o).encode(),headers={"Content-Type":"application/json"})
    return json.loads(urllib.request.urlopen(r,timeout=t).read())
j=g("http://127.0.0.1:8766/api/state")
b=j.get("bms") or {}
print("charging=%s state=%s current=%smA soc=%s" % (b.get("charging"),b.get("charge_state"),b.get("current_ma"),b.get("soc")))
print("posture=%s" % (j.get("locomotion") or {}).get("posture"))
if b.get("charging"):
    print(">>> 仍在充电，固件禁止动作。尝试唤醒三连后复测")
    for path,body in [("/api/wake",{}),("/api/run_mode",{"mode":0})]:
        try: print(path, str(p("http://127.0.0.1:8770"+path,body))[:120])
        except Exception as e: print(path,"ERR",str(e)[:80])
    time.sleep(3)
    b2=(g("http://127.0.0.1:8766/api/state").get("bms") or {})
    print("复测 charging=%s" % b2.get("charging"))
else:
    print(">>> 未充电，启动自主探索")
    print(str(p("http://127.0.0.1:8770/api/patrol/start",{"mode":"explore"}))[:300])
