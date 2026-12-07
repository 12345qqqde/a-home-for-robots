# -*- coding: utf-8 -*-
"""v4：听写兜底 + 命令短语相似度匹配（修"低置信度就丢弃"问题）。"""
p = r"D:\视觉抓取\robot_dog\robot_dog\voice_asr_sapi.py"
s = open(p, encoding="utf-8").read()

# 1) 短语表 + 相似度匹配函数
if "def fuzzy_cmd" not in s:
    fn = '''PHRASES = [
    ("stop", "停下"), ("stop", "停止"), ("stop", "急停"), ("stop", "别动"),
    ("stop", "不要动"), ("stop", "站住"), ("stop", "别走"), ("stop", "定住"), ("stop", "停"),
    ("status", "报一下状态"), ("status", "什么情况"), ("status", "现在怎么样"),
    ("status", "状态"), ("status", "报告"),
    ("lie", "趴下"), ("lie", "躺下"), ("lie", "卧倒"), ("lie", "睡觉"),
    ("stand", "站起来"), ("stand", "站起"), ("stand", "起来"), ("stand", "站好"), ("stand", "站立"),
    ("turn_left", "左转"), ("turn_left", "向左转"), ("turn_left", "朝左转"),
    ("turn_right", "右转"), ("turn_right", "向右转"), ("turn_right", "朝右转"),
    ("fwd", "前进"), ("fwd", "向前"), ("fwd", "往前"), ("fwd", "往前走"), ("fwd", "过来"),
    ("fwd", "靠近"), ("fwd", "走"),
    ("back", "后退"), ("back", "往后"), ("back", "退后"), ("back", "往回"), ("back", "回去"),
    ("left", "左移"), ("left", "往左"), ("left", "向左走"),
    ("right", "右移"), ("right", "往右"), ("right", "向右走"),
]


def fuzzy_cmd(text):
    """把听写文本映射成命令短语；失败返回 None。"""
    if not text:
        return None
    import difflib
    import re as _re
    t = strip_wake(text)
    t = _re.sub(r"[\\s,。，、!！?？.]+", "", t)
    if not t:
        return None
    for _group, ph in PHRASES:
        if ph in t:
            return t
    best, bs = None, 0.0
    for _group, ph in PHRASES:
        r = difflib.SequenceMatcher(None, t, ph).ratio()
        if r > bs:
            best, bs = ph, r
    return t if bs >= 0.72 else None


'''
    s = s.replace("def has_wake(text):", fn + "def has_wake(text):")

# 2) 流循环里的识别/兜底逻辑
old = '''                    text, conf = recognize_wav(wav)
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
                            pass
                    dur = len(seg) / 2 / SR
                    send, wake_until2, reason = decide(text, conf, args, wake_until)
                    if reason:
                        log(f"丢弃「{text}」(conf={conf:.2f}, {dur:.1f}s)：{reason}")
                        continue'''
new = '''                    text, conf = recognize_wav(wav)
                    dict_text = None
                    if (not text) or (conf < args.min_conf):
                        dict_text = recognize_dictation(wav)
                    if not args.keep:
                        try:
                            os.unlink(wav)
                        except OSError:
                            pass
                    if not text:
                        fuzzy = fuzzy_cmd(dict_text)
                        if fuzzy:
                            text, conf = fuzzy, args.min_conf
                            log(f"听写兜底：「{dict_text}」→「{fuzzy}」")
                        else:
                            log(f"没识别出命令（{len(seg)/2/SR:.2f}s，峰值 {level}），听写={dict_text}")
                            continue
                    dur = len(seg) / 2 / SR
                    send, wake_until2, reason = decide(text, conf, args, wake_until)
                    if reason and dict_text:
                        fuzzy = fuzzy_cmd(dict_text)
                        if fuzzy:
                            log(f"低置信兜底：「{text}」conf={conf:.2f} →「{fuzzy}」")
                            text, conf = fuzzy, args.min_conf
                            send, wake_until2, reason = decide(text, conf, args, wake_until)
                    if reason:
                        log(f"丢弃「{text}」(conf={conf:.2f}, {dur:.1f}s)：{reason}")
                        continue'''
if old in s:
    s = s.replace(old, new)
    open(p, "w", encoding="utf-8").write(s)
    print("patched")
else:
    print("pattern not found")
