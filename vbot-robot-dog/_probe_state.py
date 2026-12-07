import json
import urllib.request


def show(u):
    try:
        s = json.loads(urllib.request.urlopen(u, timeout=10).read())
        print(u, "keys:", list(s.keys()))
        for k, v in s.items():
            if isinstance(v, list):
                print("  ", k, "list", len(v), (v[0] if v else ""))
            elif isinstance(v, dict):
                print("  ", k, "dict", list(v.keys())[:14])
            else:
                print("  ", k, repr(v)[:100])
    except Exception as e:
        print(u, "ERR", e)


for u in ("http://127.0.0.1:8766/api/state",
          "http://127.0.0.1:8770/api/patrol",
          "http://127.0.0.1:8770/api/state"):
    show(u)
    print()
