# -*- coding: utf-8 -*-
"""离线验证 decide() 门禁逻辑（用 15:59 实采识别结果模拟）。"""
import sys
import types

sys.path.insert(0, r"D:\视觉抓取\robot_dog\robot_dog")

import voice_asr_sapi as v  # noqa: E402

args = types.SimpleNamespace(require_wake=True, min_conf=0.5)
now = v.time.time()

cases = [
    ("小狗躺下", 0.31, 0.0, "唤醒词+口令连说（低置信）"),
    ("你好小狗抱一下状态", 0.55, 0.0, "唤醒+状态"),
    ("停下", 0.75, 0.0, "停止词无唤醒"),
    ("停", 0.92, 0.0, "停止词无唤醒"),
    ("过来半", 0.97, 0.0, "无唤醒但高置信"),
    ("往前走一米", 0.42, 0.0, "无唤醒低置信-应拒"),
    ("我在我买了吧", 0.40, 0.0, "噪声-应拒"),
    ("趴下", 0.88, 0.0, "无唤醒高置信"),
    ("躺下", 0.80, now + 5, "唤醒窗口内"),
    ("躺下", 0.80, now - 5, "窗口外无唤醒-应拒"),
]
for text, conf, wake_until, note in cases:
    send, wu, reason = v.decide(text, conf, args, wake_until)
    ok = "执行" if send else ("唤醒" if wu else f"丢弃({reason})")
    print(f"{text!r:22} conf={conf:.2f} -> {ok:24} {note}")
