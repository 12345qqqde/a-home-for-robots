# -*- coding: utf-8 -*-
"""给 voice_asr_sapi.py 加 --save-dir 调试存档（幂等）。"""
p = r"D:\视觉抓取\robot_dog\robot_dog\voice_asr_sapi.py"
s = open(p, encoding="utf-8").read()
if "--save-dir" not in s:
    s = s.replace(
        '    ap.add_argument("--keep", action="store_true", help="保留临时 wav")',
        '    ap.add_argument("--keep", action="store_true", help="保留临时 wav")\n'
        '    ap.add_argument("--save-dir", help="把每段语音存到该目录（调试用）")',
    )
    s = s.replace(
        '                    wav = save_wav(seg)\n'
        '                    _a = np.frombuffer(seg, dtype="<i2")',
        '                    wav = save_wav(seg)\n'
        '                    if args.save_dir:\n'
        '                        try:\n'
        '                            os.makedirs(args.save_dir, exist_ok=True)\n'
        '                            shutil.copyfile(wav, os.path.join(args.save_dir, time.strftime("%H%M%S") + ".wav"))\n'
        '                        except OSError:\n'
        '                            pass\n'
        '                    _a = np.frombuffer(seg, dtype="<i2")',
    )
    s = s.replace("import wave\nfrom collections import deque", "import shutil\nimport wave\nfrom collections import deque")
    open(p, "w", encoding="utf-8").write(s)
    print("patched")
else:
    print("already")
