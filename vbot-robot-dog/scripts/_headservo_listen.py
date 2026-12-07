#!/usr/bin/env python3
# 监听头伺服跟踪误差（摸头/按压会让 current 偏离 target），25秒
import subprocess, re, time, os
ENV = dict(os.environ)
ENV.update(ZENOH_SESSION_CONFIG_URI="/opt/vita/aorta/edu/edu_session.json5",
           RMW_IMPLEMENTATION="rmw_zenoh_cpp", ROS_DOMAIN_ID="178",
           ROS_LOCALHOST_ONLY="1", PATH="/opt/vita/aorta/bin:" + ENV.get("PATH", ""))
A = "/opt/vita/aorta/bin/aorta"
p = subprocess.Popen([A, "topic", "echo", "/lowlevel/servo_status"],
                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=ENV)
print("=== 监听头伺服误差25秒（请摸/按狗头）===", flush=True)
t_end = time.time() + 25
buf = ""
last_print = 0
max_err = 0.0
while time.time() < t_end:
    line = p.stdout.readline()
    if not line:
        break
    buf += line
    # 提取每个 joint 的 name/target/current
    names = re.findall(r'joint_name:\s*"([^"]+)"', buf)
    targets = re.findall(r'joint_target_angle:\s*([-\d.]+)', buf)
    currents = re.findall(r'joint_current_angle:\s*([-\d.]+)', buf)
    if len(names) >= 2 and len(targets) >= 2 and len(currents) >= 2:
        errs = {}
        for n, tg, cu in zip(names, targets, currents):
            if "head" in n:
                errs[n] = abs(float(cu) - float(tg))
        if errs:
            me = max(errs.values())
            max_err = max(max_err, me)
            if me > 0.03 and time.time() - last_print > 0.4:
                print("[%.1f] 头伺服误差 %s  <<< 可能被摸/按" % (
                    time.time() % 100, {k: round(v, 3) for k, v in errs.items()}), flush=True)
                last_print = time.time()
        buf = ""
p.kill()
print("=== 结束，最大头伺服误差=%.4f rad (%.1f°) ===" % (max_err, max_err * 57.3), flush=True)
