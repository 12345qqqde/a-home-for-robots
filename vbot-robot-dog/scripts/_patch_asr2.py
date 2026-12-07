# -*- coding: utf-8 -*-
"""给 voice_asr_sapi.py 增加 dictation 兜底日志（幂等）。"""
p = r"D:\视觉抓取\robot_dog\robot_dog\voice_asr_sapi.py"
s = open(p, encoding="utf-8").read()

if "def recognize_dictation" not in s:
    fn = '''def recognize_dictation(wav_path):
    """自由听写（只用于记录"听到了什么"，不执行任何动作）。"""
    env = dict(os.environ)
    env["ASR_WAV"] = wav_path
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-File",
             os.path.join(HERE, "..", "..", "scripts", "asr_dictation.ps1")],
            capture_output=True, timeout=30, env=env,
        )
    except Exception:
        return None
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            text = out.stdout.decode(enc)
            break
        except UnicodeDecodeError:
            text = ""
    for line in reversed((text or "").splitlines()):
        line = line.strip()
        if line.startswith("DICT||"):
            parts = line.split("||")
            if len(parts) >= 2 and parts[1] not in ("", "NONE"):
                return parts[1].strip()
    return None


'''
    s = s.replace("def has_wake(text):", fn + "def has_wake(text):")

old = '''                    if not text:
                        log(f"没识别出文字（{len(seg)/2/SR:.2f}s，电平峰值 {level}）")
                        continue'''
new = '''                    if not text:
                        hear = recognize_dictation(wav)
                        log(f"没识别出命令（{len(seg)/2/SR:.2f}s，峰值 {level}），听写={hear}")
                        continue'''
if old in s:
    s = s.replace(old, new)
open(p, "w", encoding="utf-8").write(s)
print("patched:", "recognize_dictation" in s, old in s)
