import socket, urllib.request, json
for ip in ("10.20.40.96", "10.20.40.67"):
    for port in (22, 8766, 8770):
        s = socket.socket(); s.settimeout(2.0)
        rc = s.connect_ex((ip, port)); s.close()
        print(ip, port, rc)
try:
    with urllib.request.urlopen("http://10.20.40.96:8766/api/state", timeout=4) as r:
        d = json.loads(r.read()); print("8766 ok", d.get("pose"))
except Exception as e:
    print("8766 err", e)
