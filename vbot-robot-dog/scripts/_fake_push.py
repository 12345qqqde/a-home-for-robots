#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地回环测试：伪造狗推流，验证 stereo_receiver 协议与 fps 上限"""
import socket
import struct
import sys
import time

MAGIC = b"VBS1"
host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
port = int(sys.argv[2]) if len(sys.argv) > 2 else 9110
fps = float(sys.argv[3]) if len(sys.argv) > 3 else 20.0
secs = float(sys.argv[4]) if len(sys.argv) > 4 else 6.0

# 用各 18KB 的假 JPEG（模拟 Q45 双通道）
A = b"\xff\xd8\xff\xe0" + b"A" * 18000
B = b"\xff\xd8\xff\xe0" + b"B" * 18000

s = socket.create_connection((host, port), timeout=6)
s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
s.sendall(MAGIC)
interval = 1.0 / fps
t0 = time.time()
n = 0
while time.time() - t0 < secs:
    pkt = struct.pack(">BI", 0, len(A)) + A + struct.pack(">BI", 1, len(B)) + B
    s.sendall(pkt)
    n += 2
    time.sleep(interval)
el = time.time() - t0
print("推送 %d 帧 in %.2fs = %.1f fps, %.0f KB/s" % (n, el, n / el, n * 18000 / el / 1024))
s.close()
