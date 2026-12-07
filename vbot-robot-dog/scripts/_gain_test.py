# -*- coding: utf-8 -*-
"""测试：把静音段放大幅度后 SAPI 能不能识别（判断是音量太小还是音频本身不可辨）。"""
import os
import subprocess
import wave

import numpy as np

out = r"D:\视觉抓取\_seg"
tests = ["160828.wav", "160811.wav", "160701.wav", "160634.wav"]
for name in tests:
    p = os.path.join(out, name)
    if not os.path.exists(p):
        continue
    w = wave.open(p)
    n = w.getnchannels()
    fr = w.getframerate()
    a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    w.close()
    for gain in (3.0, 6.0):
        b = np.clip(a * gain, -32768, 32767).astype("<i2")
        q = p.replace(".wav", f"_x{int(gain)}.wav")
        ww = wave.open(q, "wb")
        ww.setnchannels(n)
        ww.setsampwidth(2)
        ww.setframerate(fr)
        ww.writeframes(b.tobytes())
        ww.close()
        env = {**os.environ, "ASR_WAV": q}
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-File",
                            r"D:\视觉抓取\scripts\asr_dictation.ps1"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
        print(name, f"x{gain:.0f} ->", (r.stdout or "").strip()[:120])
