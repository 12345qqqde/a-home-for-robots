import sys, traceback, json, urllib.request, numpy as np, cv2
sys.path.insert(0, r"D:\视觉抓取")
import importlib.util
spec = importlib.util.spec_from_file_location("tserver", r"D:\视觉抓取\inspect\server.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print("loaded, DOG=", m.DOG)
# 用真实 http 抓一帧并直接跑 stereo_tick 主体
t = m.Twin.__new__(m.Twin)
t.pose = {"x":-0.2,"y":0.05,"z":0.1,"yaw":2.1}
try:
    m.Twin.stereo_tick(t)
    print("stereo ok, depth_png len", len(t.depth_png or b""), "last_stereo", t.last_stereo and t.last_stereo[2].shape)
except Exception:
    traceback.print_exc()
