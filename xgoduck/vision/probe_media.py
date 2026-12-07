#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探鸭子的音视频接口：驾驶舱代理（9527 /api/media/*）与直连 9528。

    python3 probe_media.py 172.20.10.6

只看状态码、Content-Type 和前几十字节，不发运动指令、不打开舵机。
"""

import socket
import sys
import urllib.request

HOST = sys.argv[1] if len(sys.argv) > 1 else "172.20.10.6"


def try_url(url, headers=None, read=256, timeout=3.0):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(read)
            return r.status, r.headers.get("Content-Type"), data
    except urllib.error.HTTPError as exc:  # 4xx/5xx
        return exc.code, exc.headers.get("Content-Type"), exc.read(200)
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__, "", str(exc).encode()


def port_open(ip, port, timeout=1.5):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    finally:
        s.close()


def main():
    hdr = {"X-Device-Test": "1"}
    print("目标:", HOST)
    print("9527:", port_open(HOST, 9527), " 9528:", port_open(HOST, 9528))
    cases = [
        ("9527 /api/media/status", "http://%s:9527/api/media/status", hdr),
        ("9527 /api/media/camera/frame", "http://%s:9527/api/media/camera/frame", hdr),
        ("9527 /api/media/camera/stream", "http://%s:9527/api/media/camera/stream", hdr),
        ("9527 camera/stream 无头", "http://%s:9527/api/media/camera/stream", {}),
        ("9528 /api/status 直连", "http://%s:9528/api/status", hdr),
        ("9528 /api/camera/frame 直连", "http://%s:9528/api/camera/frame", hdr),
    ]
    for name, tpl, h in cases:
        code, ctype, data = try_url(tpl % HOST, h)
        head = data[:48].hex() if data and data[:1] not in b"{<" else data[:120]
        print("%-32s code=%-14s type=%-38s %s" % (name, code, ctype or "-", head))
    print("\n判读：")
    print("  status 200 + camera/frame/stream 503 -> 9527 代理在，9528 音视频服务没跑")
    print("  camera/stream 200 + multipart       -> 视频通了，可以直接接到 vision_follow")
    print("  9528 连不上                         -> 服务未部署/未启动")
    return 0


if __name__ == "__main__":
    sys.exit(main())
