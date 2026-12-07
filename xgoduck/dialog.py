#!/usr/bin/env python3
"""鸭子实时对话：耳(SenseVoice) -> 脑(豆包方舟) -> 嘴(豆包TTS/edge-tts) -> 鸭子扬声器

时序（设备是半双工，必须轮流）：
  开麦克风流 -> VAD 切句 -> 关流 -> ASR -> LLM -> TTS -> 上传WAV -> 播放 -> 再开流

用法：
  python3 dialog.py                 # 唤醒词「小鸭」进入会话，持续对话
  python3 dialog.py --no-wake       # 直接对话，不用唤醒词
  python3 dialog.py --once          # 只来一轮
  python3 dialog.py --session 120   # 一句话后 120 秒内免唤醒
"""

import argparse
import os
import sys
import re
import time
import json
import fcntl

import duck_voice as dv

try:
    import arm_ctl
except Exception:  # 机械臂模块缺失不影响纯聊天
    arm_ctl = None

SYSTEM_PROMPT = os.environ.get(
    "DUCK_SYSTEM_PROMPT",
    "你是一只桌面小鸭机器人，叫小鸭。你说话口语、简短、俏皮，每次回复不超过30个字，"
    "不要使用表情符号、括号动作或markdown。你能听懂中文，偶尔可以用一句话反问，让对话继续。"
)

FALLBACK_NO_KEY = "我的大脑还没接通，请先在后台填上火山方舟的 key，我就能陪你聊天了。"


def norm(s):
    return "".join(ch for ch in (s or "") if ch not in "，。、！？,.!?:;；：\"'“”‘’ \n\t")


def strip_wake(text, wakes):
    out = text
    for w in wakes:
        out = out.replace(w, "")
    return out.strip("，。、！？,.!? ")


ACTIONISH = re.compile(
    r"(机械臂|夹爪|关节|回零|坐下|站起来|点头|摇头|张嘴|闭嘴|转圈|挥手|抬|举|抓)")

ARM_PROTOCOL = (
    "你能控制一台 Agilex PiPER 六轴机械臂。用户想让它动时，在回复最后单独一行给出 JSON 指令"
    "（不要代码块、不要解释 JSON），其余文字照常口语聊天。可用指令：\n"
    '{"action":"angles","joints":[J1,J2,J3,J4,J5,J6]} 绝对角度(度)\n'
    '{"action":"jog","joint":1-6,"deg":-30~30} 单关节相对转动\n'
    '{"action":"gripper","pos":0-70} 0最紧 70全开\n'
    '{"action":"home"} 竖直收拢 {"action":"up"} 举向天空 {"action":"duck_pose"} 面向鸭子\n'
    '{"action":"dance"} 跳舞 {"action":"greet"} 打招呼 {"action":"status"} 报角度\n'
    '{"action":"fan","count":1-20} 1轴来回扇风\n'
    '{"action":"x5_say","text":"..."} 让小蝎说话 {"action":"x5_body","cmd":"sweep|center|release|engage|info|stop"} 控制小蝎身体\n'
    '{"action":"release"} 松开失能 {"action":"stop"} 急停\n'
    "关节：J1底座左右 J2大臂 J3小臂 J4腕转 J5腕摆 J6腕滚。"
    "限位：J1 -150~150，J2 0~180，J3 -170~0，J4 ±100，J5 ±70，J6 ±120。"
    "用户没要求机械臂动作时，绝对不要输出 JSON。"
    "回复务必简短：一句话、不超过25个字，不要寒暄、不要复述用户的话。"
)


LOCK_PATH = "/tmp/duck_dialog.lock"


def _single_instance():
    """单实例锁：防止两个 dialog 抢麦克风（2026-12-06 出过 409 Conflict）。"""
    fh = open(LOCK_PATH, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("[dialog] 已有实例在运行（%s 被占用），本次退出。" % LOCK_PATH, flush=True)
        sys.exit(3)
    fh.write(str(os.getpid()) + "\n")
    fh.flush()
    return fh  # 保持引用，进程退出自动释放


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--volume", type=int, default=80)
    ap.add_argument("--session", type=float, default=90.0, help="免唤醒会话时长(秒)")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--no-wake", action="store_true")
    ap.add_argument("--ptt", action="store_true", help="按回车说话（嘈杂环境推荐）")
    ap.add_argument("--tts", choices=["breeze", "doubao", "piper", "edge"], default=None)
    ap.add_argument("--voice", default=None)
    ap.add_argument("--no-arm", action="store_true", help="禁用机械臂语音控制")
    a = ap.parse_args()

    _lock_fh = _single_instance()  # noqa: F841

    wakes = ["小鸭小鸭", "小鸭", "鸭鸭", "鸭子"]
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    awake = a.no_wake or a.ptt
    deadline = time.time() + 1e9
    has_key = bool(os.environ.get("ARK_API_KEY") or os.environ.get("LLM_API_KEY"))
    print("[dialog] 启动 | LLM=%s | TTS=%s | 唤醒=%s" % (
        "doubao" if has_key else "未配置(将提示)",
        a.tts or os.environ.get("TTS_PROVIDER") or ("breeze" if os.environ.get("BREEZE_API_KEY") else "piper"),
        "不需要" if a.no_wake else "小鸭"),
        flush=True)

    dv.get_recognizer()   # 预热：把 1.7s 模型加载挪到启动时
    turns = 0
    while True:
        if not awake:
            print("[dialog] 待唤醒：说「小鸭小鸭」…", flush=True)
        if a.ptt:
            try:
                input("\n[回车] 开始说话…")
            except EOFError:
                break
        t0 = time.time()
        try:
            pcm, dur = dv.capture_utterance(max_wait=(30.0 if not awake else a.session))
        except Exception as e:  # 鸭子音频流偶发超时，不能炸掉整个对话循环
            print("[拾音失败] %r，2 秒后重试" % e, flush=True)
            if getattr(e, "code", None) == 409:
                try:
                    dv._duck_audio_stop()   # 清掉鸭子侧残留的播放/录音会话
                except Exception:
                    pass
            time.sleep(2)
            continue
        if not pcm:
            if not a.no_wake:
                awake = False
            continue
        t1 = time.time()
        text = dv.asr(pcm)
        t2 = time.time()
        if not text:
            continue
        print("[听] %s  (%.1fs 音频, ASR %.2fs)" % (text, dur, t2 - t1), flush=True)

        if not awake:
            if not any(norm(w) in norm(text) for w in wakes):
                continue
            awake = True
            deadline = time.time() + a.session
            text = strip_wake(text, wakes)
            if not norm(text):
                dv.say("我在呢，你说。", provider=a.tts, voice=a.voice, volume=a.volume)
                continue
        elif time.time() > deadline and not a.no_wake:
            awake = False
            continue

        # 手臂：口令命中就直接执行，不绕 LLM
        arm_said = None
        llm_arm = False
        if arm_ctl is not None and not a.no_arm:
            try:
                arm_said = arm_ctl.handle_text(text)
            except Exception as e:
                print("[ARM 失败] %r" % e, flush=True)

        # 大脑
        pre_said = False   # 口头部分是否已在动作前播过
        said_tail = ""     # 动作结果话术
        if arm_said:
            reply = arm_said
            history.append({"role": "user", "content": text})
            history.append({"role": "assistant", "content": reply})
        elif has_key:
            history.append({"role": "user", "content": text})
            msgs = history
            if arm_ctl is not None:
                # 自由控制：LLM 自己决定聊天还是发动作，动作由 run_json 白名单兜底
                msgs = history + [{"role": "system", "content": ARM_PROTOCOL}]
            try:
                reply = dv.llm_reply(msgs, temperature=0.3, max_tokens=200)
            except Exception as e:
                print("[LLM 失败] %r" % e, flush=True)
                reply = "我脑子刚才卡了一下，再说一遍好不好？"
                history.pop()
            else:
                llm_arm = False
                if arm_ctl is not None:
                    blocks = re.findall(r"\{[^{}]*\}", reply, re.S)
                    if blocks:
                        # 先把口头部分立刻播出去（用户更早听到反馈），动作执行放后面
                        text_part = reply
                        objs = []
                        for block in blocks[:3]:
                            text_part = text_part.replace(block, "")
                            obj = None
                            try:
                                obj = json.loads(block)
                            except Exception as e:
                                print("[LLM指令解析失败] %r" % e, flush=True)
                            if isinstance(obj, dict) and obj.get("action") not in (None, "none"):
                                objs.append(obj)
                        text_part = text_part.strip(" \n，。,:：")
                        if text_part:
                            try:
                                dv.say(text_part, provider=a.tts, voice=a.voice, volume=a.volume)
                                pre_said = True
                            except Exception as e:
                                print("[前置播报失败] %r" % e, flush=True)
                        elif objs:
                            # 只有动作没有口头语：垫一句短反馈，别让用户干等动作做完
                            try:
                                dv.say("好嘞。", provider=a.tts, voice=a.voice, volume=a.volume)
                                pre_said = True
                            except Exception as e:
                                print("[前置播报失败] %r" % e, flush=True)
                        said = []
                        for obj in objs:
                            try:
                                spoken = arm_ctl.run_json(obj)
                            except Exception as e:
                                print("[LLM指令失败] %r" % e, flush=True)
                                spoken = None
                            if spoken:
                                said.append(spoken)
                        if said:
                            said_tail = " ".join(said)
                        reply = text_part
                        if said:
                            reply = (reply + " " + said_tail).strip() if reply else said_tail
                            llm_arm = True
                if ACTIONISH.search(text) and not llm_arm:
                    reply = reply or "这个动作我没执行，再说详细点，比如把机械臂举高一点。"
                history.append({"role": "assistant", "content": reply})
                if len(history) > 9:
                    history = [history[0]] + history[-8:]
        else:
            reply = FALLBACK_NO_KEY
        t3 = time.time()

        # 嘴（动作前已播过口头部分时，只补播动作结果，避免重复）
        to_say = said_tail if pre_said else reply
        if to_say:
            try:
                prov, sdur = dv.say(to_say, provider=a.tts, voice=a.voice, volume=a.volume)
            except Exception as e:
                print("[TTS/播放失败] %r，冷却 2 秒" % e, flush=True)
                time.sleep(2)
                continue
        t4 = time.time()
        print("[说:%s] %s  (脑 %.2fs | TTS+播 %.2fs | 总 %.2fs)" % (
            "动作" if (arm_said or llm_arm) else "聊天", reply, t3 - t2, t4 - t3, t4 - t0), flush=True)

        turns += 1
        deadline = time.time() + a.session
        if a.once:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())