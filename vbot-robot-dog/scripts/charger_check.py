import urllib.request, json
j=json.loads(urllib.request.urlopen("http://127.0.0.1:8766/api/state", timeout=30).read())
print("bms      :", j.get("bms"))
print("locomotion:", j.get("locomotion"))
print("sm       :", j.get("sm"))
print("errors   :", (j.get("errors") or [])[-3:])
