# -*- coding: utf-8 -*-
"""检查 _seg 里保存的分段 wav：时长/电平/各通道能量。"""
import glob
import os
import wave

import numpy as np

for f in sorted(glob.glob(r"D:\视觉抓取\_seg\16*.wav"))[-6:]:
    try:
        w = wave.open(f)
        n = w.getnchannels()
        fr = w.getframerate()
        data = w.readframes(w.getnframes())
        w.close()
        a = np.frombuffer(data, dtype="<i2")
        dur = len(a) / n / fr
        rms = float(np.sqrt(np.mean(a.astype(float) ** 2)))
        if n == 6:
            ch = [round(float(np.sqrt(np.mean(a[c::6].astype(float) ** 2)))) for c in range(6)]
            print(os.path.basename(f), f"{dur:.2f}s {n}ch rms={rms:.0f} ch_rms={ch}")
        else:
            print(os.path.basename(f), f"{dur:.2f}s {n}ch {fr}Hz rms={rms:.0f}")
    except Exception as e:  # noqa: BLE001
        print(os.path.basename(f), "ERR", e)
