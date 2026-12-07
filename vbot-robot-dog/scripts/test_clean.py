import importlib.util as u
import sys

sp = u.spec_from_file_location("dp", r"D:\视觉抓取\robot_dog\robot_dog\dog_patrol.py")
m = u.module_from_spec(sp)
try:
    sp.loader.exec_module(m)
except SystemExit:
    pass
except Exception as e:
    print("import warn", type(e).__name__, e)

f = getattr(m, "_clean_detail", None)
print("has _clean_detail:", bool(f))
if f:
    a = 'pleted_nodes": 0, "current_node": "" } Result: { "duration_ms": 5393, "error_category": "NONE" }'
    b = "error: the following required arguments were not provided: <ACTION>"
    c = 'Result: { "duration_ms": 2612, "error_category": "COLLISION" }'
    for s in (a, b, c):
        print(repr(f(s)))
