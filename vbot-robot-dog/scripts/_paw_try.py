import json, subprocess, time, sys
A = "/opt/vita/aorta/bin/aorta"
MODE = int(sys.argv[1]) if len(sys.argv) > 1 else 100


def sh(argv, t=20):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=t)
    return (p.stdout or "") + (p.stderr or "")


def call(mode, target=1, pre=False):
    req = {"target_state": target, "mode": mode, "req_id": "paw%d" % int(time.time()),
           "pre_check": pre, "action_path": "", "action_params_json": ""}
    o = sh([A, "service", "call", "/locomotion/lowlevel_action", json.dumps(req)], 30)
    print("CALL mode=%d target=%d -> %s" % (mode, target, o.replace("\n", " ")[:300]), flush=True)
    return o


def odom():
    o = sh([A, "topic", "echo", "/odometry", "--count", "3"], 12)
    zs, xs = [], []
    for line in o.splitlines():
        line = line.strip()
        if line.startswith("z:"):
            try: zs.append(float(line.split(":")[1]))
            except Exception: pass
        if line.startswith("x:"):
            try: xs.append(float(line.split(":")[1]))
            except Exception: pass
    zs.sort(); xs.sort()
    return (zs[len(zs)//2] if zs else None, xs[len(xs)//2] if xs else None)


def frame(tag):
    sh([A, "service", "call", "/get_jpeg_images", '{"camera":"left"}'], 15)
    # 直接抓一帧存盘
    o = sh([A, "topic", "echo", "/image_left_raw/h265_quarter", "--count", "1"], 10)
    open("/tmp/paw_%s.txt" % tag, "w").write(o[:400])


z0, x0 = odom()
print("BEFORE odom z=%s x=%s" % (z0, x0), flush=True)
cur = sh([A, "topic", "echo", "/locomotion/body_action_status", "--count", "1"], 10)
print("CURRENT MODE RAW:", cur.replace("\n", " ")[:300], flush=True)

call(MODE, 1, False)
time.sleep(2.5)
z1, x1 = odom()
print("DURING odom z=%s x=%s" % (z1, x1), flush=True)
time.sleep(2.0)
z2, x2 = odom()
print("AFTER  odom z=%s x=%s" % (z2, x2), flush=True)

# 恢复：关掉动作模式，回到常规 RL 行走
call(MODE, 0, False)
time.sleep(1.0)
call(6, 1, False)   # RL_TROT
z3, x3 = odom()
print("RESTORED odom z=%s x=%s" % (z3, x3), flush=True)
print("DELTA z: before=%s during=%s after=%s restored=%s" % (z0, z1, z2, z3), flush=True)
