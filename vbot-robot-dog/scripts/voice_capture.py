# -*- coding: utf-8 -*-
"""voice_capture.py —— 全字段捕获 /voice/event + /speech/ChatTtsNotification。

跑 120 秒，逐条打印 MachineLanguageEvent 的全部字段（phase/channel/
tts_code/req_id/mixer_session_id/reason）和 ChatTtsNotification。
目的：抓「我出不去了/救救我吧」那条安全播报的 tts_code。
"""
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from aorta_msgs.msg import VoiceEvent
from speech_msgs.msg import ChatTtsNotification

DUR = float(sys.argv[1]) if len(sys.argv) > 1 else 120.0
OUT = open("/tmp/voice_dump2.txt", "a", buffering=1)
Q = QoSProfile(depth=2, reliability=ReliabilityPolicy.BEST_EFFORT,
               history=HistoryPolicy.KEEP_LAST)


def ts():
    return time.strftime("%H:%M:%S")


def main():
    rclpy.init()
    node = Node("voice_capture")

    def on_voice(m):
        try:
            if getattr(m, "payload_type", 0) != 15:
                OUT.write("%s VE type=%s (非机器语,跳过)\n" % (ts(), m.payload_type))
                return
            ml = m.payload_machine_language_event
            OUT.write("%s ML phase=%s ch=%s code=%r req=%r mixer=%r reason=%r\n" % (
                ts(), ml.phase, ml.channel, ml.tts_code, ml.req_id,
                ml.mixer_session_id, ml.reason))
        except Exception as e:
            OUT.write("%s ERR voice %s\n" % (ts(), e))

    def on_chat(m):
        try:
            OUT.write("%s CHAT_TTS type=%s\n" % (ts(), m.notification_type))
        except Exception as e:
            OUT.write("%s ERR chat %s\n" % (ts(), e))

    node.create_subscription(VoiceEvent, "/voice/event", on_voice, Q)
    node.create_subscription(ChatTtsNotification, "/speech/ChatTtsNotification", on_chat, Q)
    OUT.write("%s === capture start (%.0fs) ===\n" % (ts(), DUR))
    t0 = time.time()
    while time.time() - t0 < DUR:
        rclpy.spin_once(node, timeout_sec=0.5)
    OUT.write("%s === capture end ===\n" % ts())
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
