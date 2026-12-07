# -*- coding: utf-8 -*-
"""volume_probe.py —— rclpy 直调 /volume_control，探测合法 app_name。"""
import rclpy
from rclpy.node import Node
from speech_msgs.srv import VolumeControl

CANDS = ["", "machine_language", "machineLanguage", "tts", "chat", "chat_tts",
         "system", "safety", "voice", "aorta", "audio", "media", "music",
         "alarm", "notification", "prompt", "default", "MachineLanguage"]

rclpy.init()
node = Node("volume_probe")
cli = node.create_client(VolumeControl, "/volume_control")
if not cli.wait_for_service(timeout_sec=10.0):
    print("SERVICE NOT AVAILABLE")
else:
    print("service ok")
    for app in CANDS:
        req = VolumeControl.Request()
        req.app_name = app
        req.volume = 50
        fut = cli.call_async(req)
        rclpy.spin_until_future_complete(node, fut, timeout_sec=6.0)
        try:
            r = fut.result()
            print("app=%-18r success=%s vol=%s msg=%r" % (app, r.success, r.current_volume, r.message))
        except Exception as e:
            print("app=%-18r TIMEOUT/ERR %s" % (app, e))
node.destroy_node()
rclpy.shutdown()
