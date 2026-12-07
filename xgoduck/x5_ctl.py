#!/usr/bin/env python3
"""X5(小蝎) 控制层: 通过 TCP 控制 172.20.10.9 上的 TTS(9100) 和身体服务(9101).

X5 上的服务 (见其 start.sh):
  tts_server.py  9100  收 UTF-8 文本(换行结尾)就说出来, 回 OK/ERR
  body_server.py 9101  收一行 JSON 舵机命令, 回一行 JSON
    {"cmd":"sweep","span":120,"times":2,"speed":600}  左右摆几下
    {"cmd":"move","pos":2048,"speed":600}             转到指定位置
    {"cmd":"center"}                                  回中
    {"cmd":"torque","on":false}                       松力/上力
    {"cmd":"info"}                                    位置/电压/温度
    {"cmd":"stop"}                                    立刻停下并松力
"""
import os
import json
import socket

IP = os.environ.get("X5_HOST", "172.20.10.9")


def say(text, timeout=25):
    """让小蝎说话, 返回给小鸭念的结果话术."""
    text = (text or "").strip()
    if not text:
        return "说什么呀，给句话。"
    try:
        s = socket.create_connection((IP, 9100), timeout=6)
    except Exception as e:
        return "连不上小蝎的语音服务: %s" % e
    s.settimeout(timeout)
    try:
        s.sendall(text.encode("utf-8") + b"\n")
        buf = b""
        try:
            while len(buf) < 256:
                d = s.recv(128)
                if not d:
                    break
                buf += d
                if b"OK" in buf or b"ERR" in buf:
                    break
        except socket.timeout:
            pass
    finally:
        s.close()
    out = buf.decode("utf-8", errors="replace").strip()
    if out.startswith("OK"):
        return "小蝎说完了：%.20s" % text
    return "小蝎语音服务异常: %s" % (out or "超时无回复")


def body(obj, timeout=20):
    """发一条身体命令, 返回 JSON 回复字符串."""
    try:
        s = socket.create_connection((IP, 9101), timeout=6)
    except Exception as e:
        return "连不上小蝎的身体服务: %s" % e
    s.settimeout(timeout)
    try:
        s.sendall((json.dumps(obj) + "\n").encode("utf-8"))
        buf = b""
        while True:
            d = s.recv(256)
            if not d:
                break
            buf += d
            if b"\n" in buf:
                break
    except Exception as e:
        return "小蝎身体服务异常: %s" % e
    finally:
        s.close()
    return buf.decode("utf-8", errors="replace").strip() or "小蝎没回话"


def sweep(span=120, times=2, speed=600):
    return body({"cmd": "sweep", "span": int(span), "times": int(times), "speed": int(speed)})


def move(pos, speed=600):
    return body({"cmd": "move", "pos": int(pos), "speed": int(speed)})


def center():
    return body({"cmd": "center"})


def info():
    return body({"cmd": "info"})


def release():
    return body({"cmd": "torque", "on": False})


def engage():
    return body({"cmd": "torque", "on": True})


def stop():
    return body({"cmd": "stop"})
