# -*- coding: utf-8 -*-
"""修正：dictation 兜底在删除临时 wav 之前执行。"""
p = r"D:\视觉抓取\robot_dog\robot_dog\voice_asr_sapi.py"
s = open(p, encoding="utf-8").read()

old = '''                    text, conf = recognize_wav(wav)
                    if not args.keep:
                        try:
                            os.unlink(wav)
                        except OSError:
                            pass
                    if not text:
                        hear = recognize_dictation(wav)
                        log(f"没识别出命令（{len(seg)/2/SR:.2f}s，峰值 {level}），听写={hear}")
                        continue'''
new = '''                    text, conf = recognize_wav(wav)
                    if not text:
                        hear = recognize_dictation(wav)
                        if not args.keep:
                            try:
                                os.unlink(wav)
                            except OSError:
                                pass
                        log(f"没识别出命令（{len(seg)/2/SR:.2f}s，峰值 {level}），听写={hear}")
                        continue
                    if not args.keep:
                        try:
                            os.unlink(wav)
                        except OSError:
                            pass'''
if old in s:
    s = s.replace(old, new)
    open(p, "w", encoding="utf-8").write(s)
    print("fixed")
else:
    print("pattern not found")
