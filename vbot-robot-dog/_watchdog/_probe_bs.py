import json, urllib.request, time

def j(url, t=6):
    return json.loads(urllib.request.urlopen(url, timeout=t).read())

for name, u in [("8775/state", "http://127.0.0.1:8775/api/state"),
                ("8775/pointcloud", "http://127.0.0.1:8775/api/pointcloud"),
                ("8766/state", "http://127.0.0.1:8766/api/state")]:
    try:
        d = j(u)
        if "state" in name:
            print(name, "keys:", sorted(d.keys()))
            print("  age:", {k: round(v, 1) if isinstance(v, (int, float)) else v for k, v in (d.get("age") or {}).items()})
            print("  err:", json.dumps(d.get("err"), ensure_ascii=False)[:220])
            v = d.get("vision") or {}
            print("  vision_keys:", list(v.keys())[:12])
            print("  traj_n:", d.get("traj_n"), "grid:", (d.get("grid") or {}).get("shape") if isinstance(d.get("grid"), dict) else None)
        else:
            print(name, "200", json.dumps(d, ensure_ascii=False)[:300])
    except Exception as e:
        print(name, "FAIL", str(e)[:100])
