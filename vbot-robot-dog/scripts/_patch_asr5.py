# -*- coding: utf-8 -*-
"""v5：放宽"唤醒词+口令连说"与"高置信度口令直接执行"，避免用户说话被丢弃。"""
p = r"D:\视觉抓取\robot_dog\robot_dog\voice_asr_sapi.py"
s = open(p, encoding="utf-8").read()

old = '''    stripped = strip_wake(text)
    if stripped != text:
        if not stripped:
            return None, time.time() + WAKE_WINDOW_S, None
        if conf >= args.min_conf:
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    if time.time() < wake_until and looks_cmd(text):
        if conf >= args.min_conf:
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    return None, None, "缺唤醒词"'''
new = '''    stripped = strip_wake(text)
    if stripped != text:
        if not stripped:
            return None, time.time() + WAKE_WINDOW_S, None
        # 「你好小狗，趴下」连说：唤醒词已确认，口令部分放宽
        if conf >= 0.30 or looks_cmd(stripped) or fuzzy_cmd(stripped):
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    if time.time() < wake_until and (looks_cmd(text) or fuzzy_cmd(text)):
        if conf >= max(0.45, args.min_conf * 0.9):
            return text, None, None
        return None, None, f"置信度低({conf:.2f})"
    # 无唤醒词但识别得很清楚（>=0.85）：也执行（狗说话期间会冷却静音，避免自激）
    if conf >= 0.85 and (looks_cmd(text) or fuzzy_cmd(text)):
        return text, None, None
    return None, None, "缺唤醒词"'''
if old in s:
    s = s.replace(old, new)
    open(p, "w", encoding="utf-8").write(s)
    print("patched v5")
else:
    print("pattern not found")
