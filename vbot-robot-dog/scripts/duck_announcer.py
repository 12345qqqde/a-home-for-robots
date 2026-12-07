#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""duck_announcer.py — 选择性静音厂商安全播报，保留语音对话。

用户要求（2026-12-06 23:25）：只静音「我出不去了/救救我吧」这类安全播报；
语音对话（chat TTS）与其他提示音一律保留。

策略（不依赖未知短语码表）：
1. 全量记录 /voice/event 机器语事件（含 phase/code/req_id/mixer/reason）到
   announce_log.jsonl —— 先把证据记下来。
2. 「唠叨即静音」：同一 tts_code 在 NAG_WIN 秒内 REGISTER 达 NAG_N 次，
   自动进黑名单（duck_state.json 持久化，重启后仍然生效）。
   被围困播报的特征是反复唠叨；单次状态播报（趴下/唤醒）不会触发。
3. 命中黑名单的播报：REGISTER(phase 0/1) 时立刻把全局音量压到 0，
   对应 req_id 的 END(phase 3) 到达后恢复 DEFAULT_VOL。
   音量操作走 aorta CLI（zenoh），与 rclpy(fastrtps) 事件订阅互不干扰。
4. /speech/ChatTtsNotification（语音对话通道）完全不碰 —— 本守护进程
   不订阅、不压音量，对话照常出声。

注意：volume 恢复用 DEFAULT_VOL（aorta 无读接口，只能设）。
"""
import collections
import json
import os
import subprocess
import sys
import time

STATE = "/userdata/vbot/robot_dog/duck_state.json"
LOG = "/userdata/vbot/robot_dog/announce_log.jsonl"
ZENOH_URI = "/opt/vita/aorta/edu/edu_session.json5"
DEFAULT_VOL = 60          # 静音后恢复到的音量（狗上没有读音量接口，只能写）
NAG_N = 4                 # 同一 code 在窗口内 REGISTER 达到该次数 => 拉黑
NAG_WIN = 600.0           # 唠叨判定窗口（秒）


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d.get("blacklist"), list):
            return d
    except Exception:
        pass
    return {"blacklist": []}


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def aorta_volume(vol):
    """设置全局音量；返回调用是否成功。"""
    env = dict(os.environ)
    env["ZENOH_SESSION_CONFIG_URI"] = ZENOH_URI
    env["RMW_IMPLEMENTATION"] = "rmw_zenoh_cpp"
    try:
        r = subprocess.run(
            ["aorta", "service", "call", "/volume_control",
             "{app_name: robot_dog, volume: %d}" % vol],
            env=env, capture_output=True, timeout=8)
        ok = b"SUCCESS" in (r.stdout or b"") or b"Volume set" in (r.stdout or b"")
        sys.stderr.write("[vol %d] rc=%s ok=%s out=%s\n" % (
            vol, r.returncode, ok, (r.stdout or b"")[:120]))
        return ok
    except Exception as e:
        sys.stderr.write("[vol %d] fail %s\n" % (vol, e))
        return False


def main():
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
    from rclpy.context import Context
    from rclpy.executors import SingleThreadedExecutor
    from aorta_msgs.msg import VoiceEvent

    st = load_state()
    blacklist = set(st["blacklist"])
    counts = collections.defaultdict(collections.deque)  # code -> deque[ts]
    ducked = {}          # req_id -> True（音量被我们压下去了）
    logf = open(LOG, "a", buffering=1)
    sys.stderr.write("duck_announcer start: blacklist=%s default_vol=%d\n"
                     % (sorted(blacklist), DEFAULT_VOL))
    logf.write(json.dumps({"ev": "start", "t": time.time(),
                           "blacklist": sorted(blacklist)}) + "\n")

    # 关键：照抄 dog_node 的私有 Context + 私有 Executor 写法。
    # rclpy.init() 全局 context + spin_once 在这台狗上收不到任何回调
    # （voice_capture.py 同样收不到，dog_node 用私有 context 能收到）。
    ctx = Context()
    ctx.init()
    node = Node("duck_announcer", context=ctx)
    ex = SingleThreadedExecutor(context=ctx)
    ex.add_node(node)

    try:
        from speech_msgs.msg import ChatTtsNotification
    except Exception:
        ChatTtsNotification = None

    def on_chat(m):
        """语音对话通道 —— 只记录，绝不静音（用户要求保留）。"""
        try:
            rec = {"t": time.time(), "ch": "chat_tts", "state": int(m.state),
                   "session": str(getattr(m, "session_id", "")),
                   "text": (getattr(m, "text", "") or "")[:60],
                   "req": str(getattr(m, "req_id", ""))}
            logf.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception as e:
            sys.stderr.write("on_chat err: %r\n" % (e,))

    def on_voice(m):
        try:
            p = getattr(m, "payload", None)
            if m.payload_type != 15 or p is None:
                return
            ev = m.payload_machine_language_event
            code = ev.tts_code or ""
            req = ev.req_id or ""
            rec = {"t": time.time(), "phase": ev.phase, "code": code,
                   "req": req, "ch": ev.channel,
                   "mix": str(getattr(ev, "mixer_session_id", "")),
                   "reason": ev.reason or ""}
            logf.write(json.dumps(rec, ensure_ascii=False) + "\n")

            now = time.time()
            if ev.phase == 0 and code:            # REGISTER：一条播报开始
                dq = counts[code]
                dq.append(now)
                while dq and now - dq[0] > NAG_WIN:
                    dq.popleft()
                if code not in blacklist and len(dq) >= NAG_N:
                    blacklist.add(code)
                    st["blacklist"] = sorted(blacklist)
                    save_state(st)
                    logf.write(json.dumps(
                        {"ev": "blacklist_add", "t": now, "code": code,
                         "n": len(dq)}) + "\n")
                    sys.stderr.write("BLACKLIST %s (nag %d)\n" % (code, len(dq)))
                if code in blacklist:
                    ducked[req] = True
                    aorta_volume(0)
                    sys.stderr.write("DUCK start code=%s req=%s\n" % (code, req))
            elif ev.phase == 3:                    # END：恢复
                was = ducked.pop(req, None)
                if was or (code in blacklist and not ducked):
                    aorta_volume(DEFAULT_VOL)
                    sys.stderr.write("DUCK end req=%s restore\n" % req)
        except Exception as e:
            sys.stderr.write("on_voice err: %r\n" % (e,))

    q = QoSProfile(depth=2, reliability=ReliabilityPolicy.BEST_EFFORT,
                   history=HistoryPolicy.KEEP_LAST)
    node.create_subscription(VoiceEvent, "/voice/event", on_voice, q)
    sys.stderr.write("subscribed /voice/event (BEST_EFFORT)\n")
    if ChatTtsNotification is not None:
        try:
            node.create_subscription(ChatTtsNotification,
                                     "/speech/ChatTtsNotification", on_chat, q)
            sys.stderr.write("subscribed /speech/ChatTtsNotification (log only)\n")
        except Exception as e:
            sys.stderr.write("chat sub fail: %r\n" % (e,))

    try:
        while True:
            ex.spin_once(timeout_sec=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        if ducked:
            aorta_volume(DEFAULT_VOL)
        try:
            node.destroy_node()
            ctx.shutdown()
        except Exception:
            pass


if __name__ == "__main__":
    main()
