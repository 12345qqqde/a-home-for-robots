"""量一下 tts 到底吃掉多少时间：同样的小角度转向，只换 tts 字段。"""
import json
import math
import time
import urllib.request

N = "http://127.0.0.1:8766"


def post(path, body, t=40):
    r = urllib.request.Request(N + path, data=json.dumps(body).encode(),
                               headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=t).read())


def get(path, t=15):
    return json.loads(urllib.request.urlopen(N + path, timeout=t).read())


def turn_goal(tts, ang=0.2):
    ta = [{"name": "task_id", "value_json": json.dumps("tts_%d" % int(time.time() * 1000))},
          {"name": "angle_rad", "value_json": json.dumps(ang)},
          {"name": "tts", "value_json": json.dumps(tts)}]
    return {"source": "robot_dog", "input_type": "DagPresetRef",
            "input": {"relative_path": "atom/rotate_param.json", "template_args": ta}}


for tts in ("confirm", "", "none"):
    try:
        t0 = time.time()
        r = post("/api/action", {"goal": turn_goal(tts), "timeout": 10})
        wall = time.time() - t0
        w = r.get("wait") or ""
        d = ""
        import re
        m = re.search(r'"duration_ms"\s*:\s*(\d+)', w)
        if m:
            d = "%.2fs" % (int(m.group(1)) / 1000)
        print("tts=%-8r wall=%.2fs rcp=%-7s status=%s" % (tts, wall, d, r.get("status")),
              flush=True)
        if not r.get("ok"):
            print("   detail:", w[-200:].replace("\n", " "), flush=True)
    except Exception as e:
        print("tts=%r ERR %s" % (tts, e), flush=True)
    time.sleep(1.5)
