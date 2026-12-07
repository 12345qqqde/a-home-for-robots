import json, subprocess, time
A = "/opt/vita/aorta/bin/aorta"

def call(mode, pre=True, path="", params=""):
    req = {"target_state": 1, "mode": mode, "req_id": "probe%d" % int(time.time()),
           "pre_check": pre, "action_path": path, "action_params_json": params}
    p = subprocess.run([A, "service", "call", "/locomotion/lowlevel_action", json.dumps(req)],
                       capture_output=True, text=True, timeout=25)
    o = (p.stdout or "") + (p.stderr or "")
    suc = "success: true" in o or "SUCCESS" in o
    msg = ""
    for line in o.splitlines():
        if "message:" in line or "error_code:" in line or "error_detail:" in line:
            msg += line.strip() + " | "
    print("mode=%-4d pre=%s -> ok=%s %s" % (mode, pre, suc, msg[:220]), flush=True)
    return o

# 只做 pre_check，不真执行：看哪些动作模式是被系统承认的
for m in (100, 101, 102, 103, 8, 9):
    call(m, True)
    time.sleep(0.6)
