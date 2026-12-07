# -*- coding: utf-8 -*-
"""改 dog_voice.py：
1) 趴下改用官方 /locomotion/lowlevel_action mode=4 (SAFE_LAYDOWN_SEQUENCE)；
2) 动作先出声确认（"好的"）再执行，降低体感延时；
3) 站起的三步之间缩短等待。
"""
p = r"D:\视觉抓取\robot_dog\robot_dog\dog_voice.py"
s = open(p, encoding="utf-8").read()

# 1) lie 用 lowlevel_action
old_lie = '''    if action == "lie":
        steps = []
        for name, payload in (("/locomotion/control_disable", {}),
                              ("/system/power_saving/enable", {})):
            r = svc(name, payload)
            steps.append(f"{name.split('/')[-1]}={r['status'] or r['message'][:20]}")
            time.sleep(1.5)
        return True, "趴下：" + "，".join(steps)'''
new_lie = '''    if action == "lie":
        r = svc("/locomotion/lowlevel_action", {"mode": 4})  # SAFE_LAYDOWN_SEQUENCE
        ok = bool(r.get("ok")) or "SUCCESS" in str(r.get("status"))
        detail = f"lowlevel_action(mode=4)={r.get('status') or r.get('message', '')[:40]}"
        if not ok:
            # 兜底：旧两步流程
            r2 = svc("/locomotion/control_disable", {})
            r3 = svc("/system/power_saving/enable", {})
            detail += f"; 兜底 control_disable={r2.get('status')}, power_saving={r3.get('status')}"
        return True, "趴下：" + detail'''
assert old_lie in s
s = s.replace(old_lie, new_lie)

# 2) 站起等待缩短
s = s.replace('steps.append(f"{name.split(\'/\')[-1]}={r[\'status\'] or r[\'message\'][:20]}")\n            time.sleep(1.2)',
              'steps.append(f"{name.split(\'/\')[-1]}={r[\'status\'] or r[\'message\'][:20]}")\n            time.sleep(0.6)')

# 3) 先出声再执行（体感更快）
old_call = '''    ok, detail = act(action, value)
    spoken = {"forward": "好的，往前走", "back": "好的，往后退",
              "left": "好的，向左移", "right": "好的，向右移",
              "turn_left": "好的，向左转", "turn_right": "好的，向右转",
              "stand": "好的，我站起来了", "stop": "好的，我停下"}.get(action, "好的")
    speak(spoken if ok else "没执行成功")'''
new_call = '''    spoken = {"forward": "好的，往前走", "back": "好的，往后退",
              "left": "好的，向左移", "right": "好的，向右移",
              "turn_left": "好的，向左转", "turn_right": "好的，向右转",
              "lie": "好的，我趴下", "stand": "好的，我站起来",
              "stop": "好的，我停下"}.get(action, "好的")
    speak(spoken)  # 先出声确认，再执行，降低体感延时
    ok, detail = act(action, value)
    if not ok:
        speak("没执行成功")'''
assert old_call in s
s = s.replace(old_call, new_call)

open(p, "w", encoding="utf-8").write(s)
print("dog_voice patched")
