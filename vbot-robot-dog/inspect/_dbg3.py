import sys, traceback, importlib.util
spec = importlib.util.spec_from_file_location("tserver", r"D:\视觉抓取\inspect\server.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
t = m.Twin()
t.pose = {"x":-0.2,"y":0.05,"z":0.1,"yaw":2.1}
try:
    t.stereo_tick()
    print("stereo ok; depth png", len(t.depth_png or b""), "points", len(t.points), "seq", t.seq)
except Exception:
    traceback.print_exc()
